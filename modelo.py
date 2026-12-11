"""
modelo.py   (V1.3)
==================
Motor matemático del Optimizador del Ciclo de Operaciones Mineras.

    PERFORACIÓN -> VOLADURA -> CARGUÍO -> LIMPIEZA -> TRANSPORTE -> RELLENO

Modelo de PLANIFICACIÓN AGREGADA MENSUAL (programación lineal entera):
  variable    d_f = disparos por mes en el frente f (enteros)
  objetivo    maximizar toneladas/día (o margen S/día)
  restricciones  capacidad de cada etapa (horas-equipo) + ocupación de cada frente + máximo de disparos

Novedades V1.3: dilución y recuperación minera (distinta de la metalúrgica), balance de masas y de metal,
mineral aprovechable vs. material manipulado, avance mínimo / reservas / límite de explotación por frente,
diagnóstico de factibilidad, modelo económico (costos variables, fijos e incrementales), mínimos técnicos
configurables, estado Ficticio/Validado de los parámetros y análisis CONJUNTO de restricciones limitantes.

Novedades V1.2: validación centralizada (validar_datos), tiempos clasificados (seguridad / técnicos /
improductivos), ciclo de corte y relleno, balance de masas en la limpieza, estado del solucionador con
cota y brecha, verificación de factibilidad y huella de resultados.
"""
import hashlib
import json
import math
import time
from copy import deepcopy

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from datos_mina import (ALCANCE_MODELO, CUCHARA_MAX_T, CUCHARA_MIN_T, ESTADO_VALIDADO, ESTADOS_PARAM, ETAPAS,
                        LINEAS_COSTO, MINIMOS_TECNICOS, NOMBRE_ETAPA, NOMBRE_LINEA_COSTO, PARAM_CLAVES,
                        PARAMS_IMPRODUCTIVOS, PARAMS_SEGURIDAD_Y_TECNICOS, TIPO_CYR, TIPOS_LABOR, UNIDAD_CUCHARA)

EPS = 1e-9
G_POR_OZ = 31.1035
TOL_REL = 1e-6                 # tolerancia relativa de factibilidad / de restricción activa
TIEMPO_LIMITE_S = 30.0         # límite de tiempo del solucionador entero
CAMPOS_ESCENARIO = {"nombre", "dN", "dDF", "rend_mult", "t_improd_mult", "t_obligatorio_mult"}


# ---------------------------------------------------------------------------
# 0. Excepciones
# ---------------------------------------------------------------------------
class ErrorDeValidacion(ValueError):
    """Datos o escenarios inválidos. 'errores' contiene todos los mensajes."""

    def __init__(self, errores):
        self.errores = list(errores)
        super().__init__("\n".join("• " + e for e in self.errores))


class ErrorSolucion(RuntimeError):
    """El solucionador no entregó una solución verificable."""


class ErrorFactibilidad(ErrorSolucion):
    """El modelo no tiene plan factible (p. ej. metas de avance mínimo imposibles). 'diagnostico' explica por qué."""

    def __init__(self, mensaje, diagnostico=None):
        self.diagnostico = diagnostico or {}
        super().__init__(mensaje)


class ResultadoObsoleto(RuntimeError):
    """Se intentó usar resultados que ya no corresponden a los datos de entrada."""


# ---------------------------------------------------------------------------
# 1. Validación centralizada
# ---------------------------------------------------------------------------
def _es_num(v):
    return isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool) and math.isfinite(float(v))


def _es_entero(v):
    return _es_num(v) and abs(float(v) - round(float(v))) < 1e-9


# regla: (tipo, descripción)  tipos: pos, nonneg, frac, pct100, pct_rem, int_pos, bin
REGLAS_PARAM = {
    "guardias_dia": ("int_pos", "guardias por día"),
    "horas_efectivas_guardia": ("pos", "horas efectivas por guardia"),
    "dias_mes": ("pos", "días operativos por mes"),
    "vel_cargado_kmh": ("pos", "velocidad del camión cargado"),
    "vel_vacio_kmh": ("pos", "velocidad del camión vacío"),
    "factor_llenado": ("frac", "factor de llenado del camión"),
    "vel_scoop_cargado_kmh": ("pos", "velocidad del scoop cargado"),
    "vel_scoop_vacio_kmh": ("pos", "velocidad del scoop vacío"),
    "llenado_cuchara": ("frac", "llenado de cuchara (carguío)"),
    "llenado_cuchara_limpieza": ("frac", "llenado de cuchara (limpieza)"),
    "limpieza_con_scoop": ("bin", "limpieza con scoop (1/0)"),
    "pct_limpieza_final": ("pct_rem", "material remanente (%)"),
    "t_ventilacion_h": ("nonneg", "tiempo de ventilación"),
    "t_desatado_h": ("nonneg", "tiempo de desatado"),
    "t_curado_relleno_h": ("nonneg", "tiempo de curado del relleno"),
    "t_habilitacion_h": ("nonneg", "tiempo de habilitación"),
    "t_fijo_transporte_min": ("nonneg", "tiempo fijo del camión"),
    "t_fijo_scoop_min": ("nonneg", "tiempo fijo del scoop"),
    "t_improductivo_h": ("nonneg", "tiempo improductivo en el frente"),
    "precio_oro_usd_oz": ("pos", "precio del oro"),
    "recuperacion_pct": ("pct100", "recuperación metalúrgica (%)"),
    "costo_operativo_usd_t": ("nonneg", "costo general de mina no desglosado"),
    "ley_corte_gt": ("nonneg", "ley de corte"),
    "ley_desmonte_gt": ("nonneg", "ley del desmonte de dilución"),
    "min_t_ventilacion_h": ("nonneg", "mínimo técnico de ventilación"),
    "min_t_desatado_h": ("nonneg", "mínimo técnico de desatado"),
    "min_t_curado_relleno_h": ("nonneg", "mínimo técnico de curado del relleno"),
    "min_t_habilitacion_h": ("nonneg", "mínimo técnico de habilitación"),
    "costo_perforacion_usd_m": ("nonneg", "costo de perforación"),
    "costo_voladura_usd_taladro": ("nonneg", "costo de voladura"),
    "costo_carguio_usd_t": ("nonneg", "costo de carguío"),
    "costo_transporte_usd_t": ("nonneg", "costo de transporte"),
    "costo_relleno_usd_m3": ("nonneg", "costo de relleno"),
    "costo_planta_usd_t": ("nonneg", "costo de planta"),
    "costo_desmonte_usd_t": ("nonneg", "costo de disposición de desmonte"),
    "costo_fijo_mina_mes_usd": ("nonneg", "costo fijo mensual de mina"),
}


def _chequear(err, valor, tipo, etiqueta):
    """Aplica una regla genérica; agrega el mensaje a 'err' si falla."""
    if not _es_num(valor):
        err.append(f"{etiqueta}: debe ser un número finito (no vacío, NaN ni infinito); se recibió {valor!r}.")
        return
    v = float(valor)
    if tipo == "pos" and not v > 0:
        err.append(f"{etiqueta}: debe ser mayor que 0 (se recibió {v:g}).")
    elif tipo == "nonneg" and v < 0:
        err.append(f"{etiqueta}: no puede ser negativo (se recibió {v:g}).")
    elif tipo == "frac" and not 0 < v <= 1:
        err.append(f"{etiqueta}: debe estar en (0, 1] (se recibió {v:g}).")
    elif tipo == "pct100" and not 0 < v <= 100:
        err.append(f"{etiqueta}: debe estar en (0 %, 100 %] (se recibió {v:g}).")
    elif tipo == "pct_rem" and not 0 <= v < 100:
        err.append(f"{etiqueta}: debe estar en [0 %, 100 %) (se recibió {v:g}).")
    elif tipo == "dil" and not 0 <= v <= 60:
        err.append(f"{etiqueta}: la dilución debe estar entre 0 % y 60 % (se recibió {v:g}).")
    elif tipo == "int_pos" and not (_es_entero(v) and v >= 1):
        err.append(f"{etiqueta}: debe ser un entero mayor o igual que 1 (se recibió {v:g}).")
    elif tipo == "bin" and v not in (0, 1):
        err.append(f"{etiqueta}: debe ser 0 o 1 (se recibió {v:g}).")


def validar_datos(datos):
    """Validación centralizada de la base de datos. Devuelve la lista de errores (vacía si todo es válido)."""
    err = []
    if not isinstance(datos, dict) or not all(k in datos for k in ("parametros", "frentes", "equipos")):
        return ["La base de datos debe contener 'parametros', 'frentes' y 'equipos'."]
    p, frentes, eq = datos["parametros"], datos["frentes"], datos["equipos"]

    # --- parámetros generales
    for c in PARAM_CLAVES:
        if c not in p:
            err.append(f"Falta el parámetro '{c}'.")
            continue
        tipo, desc = REGLAS_PARAM[c]
        _chequear(err, p[c], tipo, f"Parámetro '{c}' ({desc})")
    if _es_num(p.get("guardias_dia")) and _es_num(p.get("horas_efectivas_guardia")):
        jornada = float(p["guardias_dia"]) * float(p["horas_efectivas_guardia"])
        if jornada > 24 + 1e-9:
            err.append(f"La jornada diaria ({p['guardias_dia']} guardias x {p['horas_efectivas_guardia']} h = {jornada:g} h) "
                       f"supera las 24 horas del día.")

    # --- mínimos técnicos configurables: el tiempo ingresado nunca puede ser menor que su mínimo
    for t_clave, m_clave in MINIMOS_TECNICOS.items():
        if _es_num(p.get(t_clave)) and _es_num(p.get(m_clave)) and float(p[t_clave]) < float(p[m_clave]) - 1e-12:
            err.append(f"Parámetro '{t_clave}': {float(p[t_clave]):g} h está por debajo del mínimo técnico configurado "
                       f"'{m_clave}' = {float(p[m_clave]):g} h. Un tiempo de seguridad o técnico no puede ser menor que "
                       f"su mínimo; si el mínimo es incorrecto, corríjalo documentando su fuente.")

    # --- estado de los parámetros (Ficticio / Validado)
    est = datos.get("estado_parametros")
    if est is not None:
        if not isinstance(est, dict):
            err.append("'estado_parametros' debe ser un diccionario {parámetro: {estado, fuente}}.")
        else:
            for c_, v_ in est.items():
                if c_ not in PARAM_CLAVES:
                    err.append(f"Estado de parámetro desconocido: '{c_}'.")
                elif not isinstance(v_, dict) or v_.get("estado") not in ESTADOS_PARAM:
                    err.append(f"Parámetro '{c_}': el estado debe ser uno de {', '.join(ESTADOS_PARAM)}.")
                elif v_["estado"] == ESTADO_VALIDADO and not str(v_.get("fuente", "")).strip():
                    err.append(f"Parámetro '{c_}': un valor «Validado» exige indicar su fuente (norma, estudio, medición).")

    # --- frentes
    if not isinstance(frentes, list) or len(frentes) == 0:
        err.append("Debe existir al menos un frente de trabajo.")
        frentes = []
    vistos = set()
    for k, f in enumerate(frentes, 1):
        fid = str(f.get("id", "")).strip() if isinstance(f, dict) else ""
        et = f"Frente #{k} ('{fid}')"
        if not isinstance(f, dict):
            err.append(f"{et}: formato inválido.")
            continue
        if not fid:
            err.append(f"{et}: el identificador no puede estar vacío.")
        elif fid in vistos:
            err.append(f"Identificador de frente duplicado: '{fid}'.")
        vistos.add(fid)
        if f.get("tipo_labor") not in TIPOS_LABOR:
            err.append(f"{et}: tipo_labor debe ser uno de {', '.join(TIPOS_LABOR)} (se recibió {f.get('tipo_labor')!r}).")
        for key, tipo in [("ancho_m", "pos"), ("alto_m", "pos"), ("long_taladro_m", "pos"), ("densidad_t_m3", "pos"),
                          ("eficiencia_avance", "frac"), ("ley_au_gt", "nonneg"), ("distancia_m", "nonneg"),
                          ("dist_scoop_m", "nonneg"), ("disparos_max", "nonneg"),
                          ("dilucion_pct", "dil"), ("recuperacion_minera_pct", "pct100"), ("avance_min_m_mes", "nonneg"),
                          ("reserva_mineral_t", "pos"), ("limite_explotacion_pct", "pct100")]:
            _chequear(err, f.get(key), tipo, f"{et} · {key}")
        if not _es_entero(f.get("n_taladros")) or float(f.get("n_taladros", 0)) < 1:
            err.append(f"{et} · n_taladros: debe ser un entero mayor o igual que 1 (se recibió {f.get('n_taladros')!r}).")
        if not _es_num(f.get("ratio_relleno")) or not 0 <= float(f["ratio_relleno"]) <= 1.5:
            err.append(f"{et} · ratio_relleno: debe estar en [0, 1.5] (se recibió {f.get('ratio_relleno')!r}).")

    # --- equipos
    for et_ in ETAPAS:
        e = eq.get(et_) if isinstance(eq, dict) else None
        nom = NOMBRE_ETAPA[et_]
        if not isinstance(e, dict):
            err.append(f"Falta el equipo de la etapa {nom}.")
            continue
        if not _es_entero(e.get("n")) or float(e.get("n", -1)) < 0:
            err.append(f"{nom} · número de unidades: debe ser un entero mayor o igual que 0, sin fracciones (se recibió {e.get('n')!r}).")
        _chequear(err, e.get("df"), "frac", f"{nom} · disponibilidad física (DF)")
        _chequear(err, e.get("ut"), "frac", f"{nom} · utilización (UT)")
        _chequear(err, e.get("rend"), "pos", f"{nom} · rendimiento")
        _chequear(err, e.get("costo_mes_usd"), "nonneg", f"{nom} · costo mensual por unidad (costo_mes_usd)")
    c = eq.get("carguio") if isinstance(eq, dict) else None
    if isinstance(c, dict):
        if c.get("unidad") != UNIDAD_CUCHARA:
            err.append(f"Carguío: el rendimiento debe expresarse como capacidad de cuchara en '{UNIDAD_CUCHARA}' "
                       f"(unidad recibida: {c.get('unidad')!r}). Un rendimiento en t/h NO es una capacidad de cuchara.")
        elif _es_num(c.get("rend")) and not CUCHARA_MIN_T <= float(c["rend"]) <= CUCHARA_MAX_T:
            err.append(f"Carguío: la capacidad de cuchara ({c['rend']:g} t) está fuera del rango plausible "
                       f"[{CUCHARA_MIN_T:g}, {CUCHARA_MAX_T:g}] t. ¿Es una productividad en t/h?")
    return err


def advertencias_datos(datos):
    """Avisos NO bloqueantes: protecciones desactivadas y parámetros ficticios. Lista vacía si no hay nada que avisar."""
    out = []
    p = datos.get("parametros", {})
    for t_clave, m_clave in MINIMOS_TECNICOS.items():
        if _es_num(p.get(m_clave)) and float(p[m_clave]) <= 0:
            out.append(f"PROTECCIÓN DESACTIVADA: el mínimo técnico '{m_clave}' es 0, por lo que el tiempo '{t_clave}' puede "
                       f"quedar en 0 sin ser rechazado. Configure el mínimo según el estándar de la mina.")
    est = datos.get("estado_parametros") or {}
    n_val = sum(1 for c in PARAM_CLAVES if (est.get(c) or {}).get("estado") == ESTADO_VALIDADO)
    if n_val < len(PARAM_CLAVES):
        crit = [c for c in list(MINIMOS_TECNICOS) + list(MINIMOS_TECNICOS.values())
                if (est.get(c) or {}).get("estado") != ESTADO_VALIDADO]
        out.append(f"{len(PARAM_CLAVES) - n_val} de {len(PARAM_CLAVES)} parámetros son FICTICIOS (no validados técnicamente); "
                   f"entre ellos {len(crit)} de los tiempos de seguridad/técnicos y sus mínimos. "
                   f"Los resultados son ilustrativos hasta validar los datos.")
    return out


def exigir_datos_validos(datos):
    err = validar_datos(datos)
    if err:
        raise ErrorDeValidacion(err)


def validar_escenario(esc):
    """Valida un escenario. Devuelve la lista de errores."""
    err = []
    if not isinstance(esc, dict):
        return ["El escenario debe ser un diccionario."]
    for k in esc:
        if k not in CAMPOS_ESCENARIO:
            extra = (" El multiplicador 't_mult' fue eliminado en V1.2: use 't_improd_mult' (solo tiempos improductivos "
                     "reducibles) y 't_obligatorio_mult' (solo aumentos).") if k == "t_mult" else ""
            err.append(f"Escenario: campo no permitido '{k}'.{extra}")
    nom = str(esc.get("nombre", "")).strip()
    if not nom:
        err.append("Escenario: el nombre no puede estar vacío.")
    et = f"Escenario '{nom}'"
    for etapa, inc in (esc.get("dN") or {}).items():
        if etapa not in ETAPAS:
            err.append(f"{et}: etapa desconocida '{etapa}' en dN.")
        elif not _es_entero(inc):
            err.append(f"{et}: la variación de equipos de {etapa} debe ser un entero (se recibió {inc!r}).")
    for key, lo, hi, desc in [("dDF", -0.5, 0.5, "variación de disponibilidad (fracción, ej. 0.05)"),
                              ("rend_mult", 0.0, 3.0, "multiplicador de rendimientos"),
                              ("t_improd_mult", 0.25, 3.0, "multiplicador de tiempos improductivos reducibles"),
                              ("t_obligatorio_mult", 1.0, 3.0, "multiplicador de tiempos de seguridad y técnicos (solo puede mantenerse o aumentar)")]:
        if key not in esc:
            continue
        v = esc[key]
        if not _es_num(v):
            err.append(f"{et}: {desc} debe ser un número finito (se recibió {v!r}).")
        elif key == "rend_mult":
            if not 0 < float(v) <= hi:
                err.append(f"{et}: {desc} debe estar en (0, {hi:g}] (se recibió {float(v):g}).")
        elif not lo <= float(v) <= hi:
            err.append(f"{et}: {desc} debe estar entre {lo:g} y {hi:g} (se recibió {float(v):g}).")
    return err


# ---------------------------------------------------------------------------
# 2. Escenarios (modificación de los datos)
# ---------------------------------------------------------------------------
def aplicar_ajustes(datos, aj):
    """Copia de 'datos' con el escenario 'aj' aplicado.

    aj = {"dN": {etapa: +equipos enteros}, "dDF": suma a la disponibilidad,
          "rend_mult": multiplicador de rendimientos,
          "t_improd_mult": multiplicador de tiempos IMPRODUCTIVOS reducibles,
          "t_obligatorio_mult": multiplicador (>= 1) de tiempos de SEGURIDAD y TÉCNICOS}
    Los tiempos de seguridad y técnicos jamás pueden reducirse.
    """
    exigir_datos_validos(datos)
    d = deepcopy(datos)
    if not aj:
        return d
    errores = validar_escenario(aj)
    if errores:
        raise ErrorDeValidacion(errores)
    nom = aj.get("nombre", "")
    for etapa, inc in (aj.get("dN") or {}).items():
        nuevo = d["equipos"][etapa]["n"] + int(round(inc))
        if nuevo < 0:
            errores.append(f"Escenario '{nom}': {NOMBRE_ETAPA[etapa]} quedaría con {nuevo} unidades (negativo).")
        d["equipos"][etapa]["n"] = int(nuevo)
    ddf = float(aj.get("dDF", 0.0))
    for etapa in ETAPAS:
        nuevo = d["equipos"][etapa]["df"] + ddf
        if nuevo > 1 + 1e-9 or nuevo <= 0:
            errores.append(f"Escenario '{nom}': la disponibilidad de {NOMBRE_ETAPA[etapa]} quedaría en {nuevo:.3f} "
                           f"(debe estar en (0, 1]).")
        d["equipos"][etapa]["df"] = min(1.0, nuevo)
    if errores:
        raise ErrorDeValidacion(errores)
    rm = float(aj.get("rend_mult", 1.0))
    for etapa in ETAPAS:
        if etapa == "transporte":        # el camión mejora su rendimiento con la velocidad
            d["parametros"]["vel_cargado_kmh"] *= rm
            d["parametros"]["vel_vacio_kmh"] *= rm
        elif etapa == "carguio":         # el scoop: velocidad de acarreo (la cuchara es física, no cambia)
            d["parametros"]["vel_scoop_cargado_kmh"] *= rm
            d["parametros"]["vel_scoop_vacio_kmh"] *= rm
        else:
            d["equipos"][etapa]["rend"] *= rm
    ti = float(aj.get("t_improd_mult", 1.0))
    for c in PARAMS_IMPRODUCTIVOS:
        d["parametros"][c] *= ti
    to = float(aj.get("t_obligatorio_mult", 1.0))
    for c in PARAMS_SEGURIDAD_Y_TECNICOS:
        d["parametros"][c] *= to
    exigir_datos_validos(d)
    return d


# ---------------------------------------------------------------------------
# 3. Coeficientes técnicos
# ---------------------------------------------------------------------------
def coeficientes(datos):
    """Material, metal, horas-equipo por etapa, ocupación del frente, costos y cotas de disparos por frente.

    Convención (por disparo):  O0 = volumen·densidad  (t de diseño in situ);  O = Rm·O0  (mineral recuperado);
    W = O·D/(1−D)  (desmonte de dilución, D = W/(O+W));  M = O + W  (TODO el material que se manipula).
    Si la ley diluida del frente es menor que la ley de corte, todo el disparo (M = O0) es desmonte de botadero.
    """
    exigir_datos_validos(datos)
    p, eq = datos["parametros"], datos["equipos"]
    H = p["guardias_dia"] * p["horas_efectivas_guardia"]                  # h efectivas por día
    cap_h = {et: eq[et]["n"] * H * eq[et]["df"] * eq[et]["ut"] for et in ETAPAS}
    scoop_limpia = int(round(p["limpieza_con_scoop"])) == 1
    if scoop_limpia:                       # limpieza y carguío comparten la misma flota de scoops
        cap_h["limpieza"] = cap_h["carguio"]
    r = p["pct_limpieza_final"] / 100.0    # fracción de material REMANENTE en el piso
    cuchara = eq["carguio"]["rend"]        # t por cuchara (validado)
    r_met = p["recuperacion_pct"] / 100.0  # recuperación METALÚRGICA (planta)
    g_desm = p["ley_desmonte_gt"]

    v_carg, v_vac = p["vel_cargado_kmh"] * 1000 / 60, p["vel_vacio_kmh"] * 1000 / 60
    vs_carg, vs_vac = p["vel_scoop_cargado_kmh"] * 1000 / 60, p["vel_scoop_vacio_kmh"] * 1000 / 60

    frentes = []
    for f in datos["frentes"]:
        avance = f["long_taladro_m"] * f["eficiencia_avance"]
        vol = f["ancho_m"] * f["alto_m"] * avance                       # m3 rotos por disparo
        g = f["ley_au_gt"]

        # --- MATERIAL Y METAL por disparo (dilución, recuperación minera, ley de corte)
        o0 = vol * f["densidad_t_m3"]                                   # t de diseño in situ
        dil = f["dilucion_pct"] / 100.0
        rm = f["recuperacion_minera_pct"] / 100.0
        es_mineral = ((1 - dil) * g + dil * g_desm) >= p["ley_corte_gt"] - 1e-12
        if es_mineral:
            ton_min = rm * o0                                           # mineral recuperado (sin dilución)
            ton_dil = ton_min * dil / (1 - dil)                         # desmonte de dilución mezclado con el mineral
            ton = ton_min + ton_dil                                     # TODO lo que se manipula
            ton_planta, ton_bot = ton, 0.0
            metal_ext_min = ton_min * g                                 # g de Au en el mineral recuperado
            metal_planta = metal_ext_min + ton_dil * g_desm             # g de Au que llegan a planta
            metal_perdido = (1 - rm) * o0 * g                           # g de Au que quedan en la mina (pérdida minera)
            metal_bot = 0.0
        else:                                                           # todo el disparo es desmonte de botadero
            ton_min, ton_dil = 0.0, 0.0
            ton = o0
            ton_planta, ton_bot = 0.0, ton
            metal_ext_min, metal_planta, metal_perdido = 0.0, 0.0, 0.0
            metal_bot = ton * g
        ley_dil = metal_planta / ton_planta if ton_planta > 0 else 0.0
        fino_g = metal_planta * r_met                                   # g de Au recuperados en planta
        fino_oz = fino_g / G_POR_OZ

        # --- balance de masas del carguío (sin doble contabilización): ton = ton_carg + ton_limp
        ton_limp = r * ton                                              # remanente, recogido en la limpieza final
        ton_carg = ton - ton_limp                                       # cargado en el carguío principal
        ciclo_scoop_min = p["t_fijo_scoop_min"] + f["dist_scoop_m"] / vs_carg + f["dist_scoop_m"] / vs_vac
        viajes_carg = ton_carg / (cuchara * p["llenado_cuchara"])
        viajes_limp = ton_limp / (cuchara * p["llenado_cuchara_limpieza"])
        h_carg = viajes_carg * ciclo_scoop_min / 60
        if scoop_limpia:
            h_limp = viajes_limp * ciclo_scoop_min / 60                 # horas-scoop de la limpieza final
        else:
            h_limp = (r * vol) / eq["limpieza"]["rend"]                 # horas-cuadrilla (m3 remanentes / m3/h)
        # --- transporte: se mueve TODO el material manipulado una sola vez
        ciclo_viaje_min = p["t_fijo_transporte_min"] + f["distancia_m"] / v_carg + f["distancia_m"] / v_vac
        viajes = ton / (eq["transporte"]["rend"] * p["factor_llenado"])
        h_rell = vol * f["ratio_relleno"] / eq["relleno"]["rend"]
        es_cyr = f["tipo_labor"] == TIPO_CYR

        h = {
            "perforacion": f["n_taladros"] * f["long_taladro_m"] / eq["perforacion"]["rend"],
            "voladura": f["n_taladros"] / eq["voladura"]["rend"],
            "carguio": h_carg + (h_limp if scoop_limpia else 0.0),      # pool de horas-scoop
            "limpieza": h_limp,
            "transporte": viajes * ciclo_viaje_min / 60,
            "relleno": h_rell,
        }
        # --- ocupación del frente: actividades SECUENCIALES (el transporte va en PARALELO y no ocupa el frente)
        secuencial = {
            "perforación": h["perforacion"], "voladura": h["voladura"],
            "ventilación y reingreso (seguridad)": p["t_ventilacion_h"],
            "desatado (seguridad)": p["t_desatado_h"],
            "carguío": h_carg, "limpieza": h_limp,
            "improductivos reducibles": p["t_improductivo_h"],
            "relleno (colocación)": h_rell if es_cyr else 0.0,
            "habilitación del siguiente corte (técnico)": p["t_habilitacion_h"] if es_cyr else 0.0,
        }
        t_trab = sum(secuencial.values())                               # h efectivas por disparo
        t_espera = p["t_curado_relleno_h"] if es_cyr else 0.0           # espera de calendario (curado)
        # La espera corre 24 h/día; el trabajo solo H h efectivas/día -> equivalencia en horas efectivas de frente
        t_ocup = t_trab + t_espera * H / 24.0

        # --- ECONOMÍA por disparo (cada línea se cobra una sola vez, sobre su base física)
        costos = {
            "perforacion": p["costo_perforacion_usd_m"] * f["n_taladros"] * f["long_taladro_m"],
            "voladura": p["costo_voladura_usd_taladro"] * f["n_taladros"],
            "carguio": p["costo_carguio_usd_t"] * ton,
            "transporte": p["costo_transporte_usd_t"] * ton,
            "relleno": p["costo_relleno_usd_m3"] * vol * f["ratio_relleno"],
            "planta": p["costo_planta_usd_t"] * ton_planta,
            "desmonte": p["costo_desmonte_usd_t"] * ton_bot,
            "general": p["costo_operativo_usd_t"] * ton,
        }
        costo_var = sum(costos.values())
        ingreso = fino_oz * p["precio_oro_usd_oz"]
        contribucion = ingreso - costo_var

        # --- cotas del número de disparos por mes: avance mínimo (inferior); reserva y explotación (superior)
        lb = int(math.ceil(f["avance_min_m_mes"] / avance - 1e-9)) if f["avance_min_m_mes"] > 0 else 0
        reserva_disp = math.floor(f["reserva_mineral_t"] * f["limite_explotacion_pct"] / 100.0 / o0 + 1e-9)

        fr = dict(
            id=f["id"], nombre=f["nombre"], tipo_labor=f["tipo_labor"], avance=avance, vol=vol, ton=ton,
            clase="Mineral" if es_mineral else "Desmonte", es_mineral=es_mineral,
            ton_insitu=o0, ton_mineral=ton_min, ton_desmonte_dilucion=ton_dil, ton_desmonte_botadero=ton_bot,
            ton_planta=ton_planta, ley_diseno=g, ley_diluida=ley_dil,
            metal_diseno_g=o0 * g, metal_extraido_mineral_g=metal_ext_min, metal_perdido_g=metal_perdido,
            metal_planta_g=metal_planta, metal_botadero_g=metal_bot, fino_g=fino_g, fino_oz=fino_oz,
            ton_carg=ton_carg, ton_limp=ton_limp, viajes=viajes, ciclo_viaje_min=ciclo_viaje_min,
            ciclo_scoop_min=ciclo_scoop_min, viajes_scoop_carg=viajes_carg, viajes_scoop_limp=viajes_limp,
            h_carg=h_carg, h_limp=h_limp, h=h, secuencial=secuencial, t_trab=t_trab, t_espera=t_espera,
            t_ocup=t_ocup, ingreso=ingreso, costos=costos, costo_var=costo_var, contribucion=contribucion,
            valor_t=ingreso / ton, margen_t=contribucion / ton,
            disparos_max=f["disparos_max"], lb_disparos=lb, reserva_disparos_mes=float(reserva_disp),
            avance_min_m_mes=f["avance_min_m_mes"], reserva_mineral_t=f["reserva_mineral_t"],
            limite_explotacion_pct=f["limite_explotacion_pct"])
        chequeo = list(h.values()) + [t_trab, t_ocup, ton, vol, ton_min, ton_dil, ley_dil, fino_oz, costo_var, ingreso]
        for v in chequeo:                                               # control interno
            if not math.isfinite(v) or v < 0:
                raise ErrorDeValidacion([f"Coeficiente inválido en el frente {f['id']}: {v}."])
        if not math.isfinite(contribucion):
            raise ErrorDeValidacion([f"Margen inválido en el frente {f['id']}."])
        frentes.append(fr)
    costo_eq = {et: eq[et]["n"] * eq[et]["costo_mes_usd"] for et in ETAPAS}
    return dict(H=H, cap_h=cap_h, frentes=frentes, scoop_limpia=scoop_limpia, cuchara=cuchara,
                costo_equipos_mes=float(sum(costo_eq.values())), costo_equipos_etapa=costo_eq)


# ---------------------------------------------------------------------------
# 4. Solución
# ---------------------------------------------------------------------------
def huella_datos(datos, objetivo, extra=None):
    """Huella (hash) de los datos de entrada + función objetivo (+ extra). Detecta resultados obsoletos."""
    def _def(o):
        if isinstance(o, (np.floating, np.integer)):
            return float(o)
        return str(o)
    txt = json.dumps({"d": datos, "o": objetivo, "x": extra}, sort_keys=True, default=_def)
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16]


ESTADOS_MILP = {
    0: "ÓPTIMO (probado por HiGHS)",
    1: "LÍMITE DE TIEMPO / ITERACIONES: solución factible, NO probada óptima",
    2: "INFACTIBLE",
    3: "NO ACOTADO",
    4: "ERROR / ESTADO DESCONOCIDO",
}


def verificar_solucion(A, b, ub, x, lb=None):
    """Verifica que x (entera) cumpla TODAS las restricciones y cotas. Devuelve (ok, max_violación)."""
    x = np.asarray(x, float)
    lbv = np.zeros_like(x) if lb is None else np.asarray(lb, float)
    tol_b = TOL_REL * np.maximum(1.0, np.abs(b))
    viol_rest = np.max(np.maximum(A @ x - b, 0.0) / np.maximum(1.0, np.abs(b))) if len(b) else 0.0
    viol_cota = max(float(np.max(np.maximum(lbv - x, 0.0))), float(np.max(np.maximum(-x, 0.0))),
                    float(np.max(np.maximum(x - ub, 0.0)) / max(1.0, np.max(ub))))
    viol_int = float(np.max(np.abs(x - np.round(x))))
    maxv = float(max(viol_rest, viol_cota, viol_int))
    ok = bool(np.all(A @ x <= b + tol_b) and viol_cota <= TOL_REL and viol_int <= TOL_REL)
    return ok, maxv


def _resolver_entero(c, A, b, ub, cota_lp, tiempo_limite, lb=None):
    """PL entera con HiGHS. Nunca presenta una solución no probada como óptima."""
    F = len(c)
    lbv = np.zeros(F) if lb is None else np.asarray(lb, float)
    t0 = time.perf_counter()
    r = milp(-c, constraints=LinearConstraint(A, -np.inf, b), integrality=np.ones(F),
             bounds=Bounds(lbv, ub), options={"time_limit": float(tiempo_limite), "mip_rel_gap": 1e-9})
    dt = time.perf_counter() - t0
    status = int(getattr(r, "status", 4))
    mensaje = str(getattr(r, "message", ""))
    x = getattr(r, "x", None)
    if x is None:
        if status == 2:
            raise ErrorFactibilidad("No existe un plan ENTERO factible con las metas y límites indicados "
                                    f"(avance mínimo, reservas, disparos y capacidades). Mensaje: {mensaje}")
        raise ErrorSolucion(f"El solucionador no encontró una solución entera factible. Estado: "
                            f"{ESTADOS_MILP.get(status, status)}. Mensaje: {mensaje}")
    x = np.asarray(x, float)
    if np.max(np.abs(x - np.round(x))) > 1e-6:
        raise ErrorSolucion("El solucionador devolvió valores no enteros para las variables de disparos.")
    xi = np.round(x)
    ok, maxv = verificar_solucion(A, b, ub, xi, lbv)
    if not ok:
        raise ErrorSolucion(f"La solución entera NO cumple las restricciones (violación máxima {maxv:.2e}). "
                            f"No se presenta como resultado.")
    valor = float(c @ xi)
    dual = getattr(r, "mip_dual_bound", None)
    cota_milp = float(-dual) if dual is not None and math.isfinite(dual) else float("inf")
    cota = float(min(cota_lp, cota_milp))
    brecha_abs = max(0.0, cota - valor)
    brecha_rel = brecha_abs / max(1.0, abs(valor))
    optima = status == 0
    return xi, dict(
        codigo=status, estado=ESTADOS_MILP.get(status, ESTADOS_MILP[4]), mensaje=mensaje, optima=optima,
        factible=True, verificada=True, max_violacion=maxv, valor=valor, cota_relajacion=float(cota_lp),
        cota_milp=cota_milp, cota=cota, brecha_abs=brecha_abs, brecha_rel=brecha_rel, tiempo_s=dt,
        nodos=getattr(r, "mip_node_count", None))


def _modelo_lineal(datos, objetivo):
    """Construye c, A, b, cotas y nombres del modelo (valida los datos). Función única usada por todo el motor."""
    if objetivo not in ("toneladas", "margen"):
        raise ErrorDeValidacion([f"Función objetivo desconocida: {objetivo!r} (use 'toneladas' o 'margen')."])
    co = coeficientes(datos)                     # valida los datos
    fr = co["frentes"]
    F = len(fr)
    dias = float(datos["parametros"]["dias_mes"])
    # d_f = disparos por MES (enteros); el objetivo se expresa por DÍA.
    #   toneladas -> MINERAL aprovechable (sin el desmonte de dilución);  margen -> contribución S/día
    c = np.array([f["ton_mineral"] / dias if objetivo == "toneladas" else f["contribucion"] / dias for f in fr])
    A, b, nombres, tipos = [], [], [], []
    for et in ETAPAS:                            # las restricciones de equipos usan TODO el material manipulado
        A.append([f["h"][et] for f in fr]); b.append(co["cap_h"][et] * dias)
        nombres.append(NOMBRE_ETAPA[et]); tipos.append("etapa")
    for k, f in enumerate(fr):
        fila = [0.0] * F
        fila[k] = f["t_ocup"]
        A.append(fila); b.append(co["H"] * dias)
        nombres.append("Ocupación " + f["id"]); tipos.append("frente")
    lb = np.array([float(f["lb_disparos"]) for f in fr])
    ub_disp = np.array([f["disparos_max"] * dias for f in fr], float)
    ub_res = np.array([f["reserva_disparos_mes"] for f in fr], float)
    return dict(co=co, fr=fr, F=F, dias=dias, c=c, A=np.array(A, float), b=np.array(b, float), nombres=nombres,
                tipos=tipos, lb=lb, ub=np.minimum(ub_disp, ub_res), ub_disp=ub_disp, ub_res=ub_res)


def diagnosticar_factibilidad(datos, objetivo="toneladas"):
    """Verifica si se pueden cumplir las metas de desarrollo (avance mínimo) con los recursos y límites dados.

    Devuelve dict(factible, problemas[list[str]], deficit{id: disparos/mes que faltan}, saturadas[list]).
    Si no es factible, el LP elástico (min Σ déficit de disparos) indica cuánto falta y qué recurso lo impide.
    """
    m = _modelo_lineal(datos, objetivo)
    fr, lb, ub, F = m["fr"], m["lb"], m["ub"], m["F"]
    problemas, deficit, saturadas = [], {}, []
    for k, f in enumerate(fr):
        if lb[k] > ub[k] + 1e-9:
            if m["ub_res"][k] <= m["ub_disp"][k]:
                causa = (f"la reserva disponible ({f['reserva_mineral_t']:,.0f} t con límite de explotación "
                         f"{f['limite_explotacion_pct']:g} %) permite como máximo {int(ub[k])} disparos/mes")
            else:
                causa = f"el máximo de disparos ({f['disparos_max']:g}/día x {m['dias']:g} días) permite {int(ub[k])} disparos/mes"
            problemas.append(f"Frente {f['id']}: el avance mínimo ({f['avance_min_m_mes']:g} m/mes) exige {int(lb[k])} "
                             f"disparos/mes, pero {causa}.")
            deficit[f["id"]] = float(lb[k] - ub[k])
    if problemas:
        return dict(factible=False, problemas=problemas, deficit=deficit, saturadas=[])
    if not np.any(lb > 0):
        return dict(factible=True, problemas=[], deficit={}, saturadas=[])
    # LP elástico: variables [d (F), s (F)];  min Σ s ;  A d <= b ;  d + s >= lb
    cc = np.concatenate([np.zeros(F), np.ones(F)])
    A_ub = np.vstack([np.hstack([m["A"], np.zeros((len(m["b"]), F))]), np.hstack([-np.eye(F), -np.eye(F)])])
    b_ub = np.concatenate([m["b"], -lb])
    bounds = [(0, ub[k]) for k in range(F)] + [(0, lb[k]) for k in range(F)]
    lp = linprog(cc, A_ub=A_ub, b_ub=b_ub, bounds=bounds, method="highs")
    if not lp.success:
        return dict(factible=False, problemas=["No se pudo diagnosticar la factibilidad: " + str(lp.message)],
                    deficit={}, saturadas=[])
    d_, s_ = lp.x[:F], lp.x[F:]
    uso = m["A"] @ d_
    saturadas = [m["nombres"][i] for i in range(len(m["b"])) if m["b"][i] > EPS and uso[i] >= m["b"][i] * (1 - TOL_REL)]
    if float(np.sum(s_)) > 1e-7:
        for k, f in enumerate(fr):
            if s_[k] > 1e-7:
                deficit[f["id"]] = float(s_[k])
                problemas.append(f"Frente {f['id']}: faltan ≈{s_[k]:.2f} disparos/mes (≈{s_[k] * f['avance']:.1f} m/mes) para "
                                 f"cumplir el avance mínimo de {f['avance_min_m_mes']:g} m/mes.")
        problemas.append("Restricciones que impiden cumplir las metas de desarrollo: " +
                         (", ".join(saturadas) if saturadas else "ninguna identificada") +
                         ". Opciones: ampliar esas capacidades, reducir la meta de avance o liberar ocupación del frente.")
        return dict(factible=False, problemas=problemas, deficit=deficit, saturadas=saturadas)
    return dict(factible=True, problemas=[], deficit={}, saturadas=saturadas)


def _agregar(co, d, dias, p):
    """Totales por día del plan d (disparos/día por frente): material, metal, economía y balances."""
    fr = co["frentes"]

    def S(key):
        return float(sum(f[key] * di for f, di in zip(fr, d)))

    ton_manip, ton_min = S("ton"), S("ton_mineral")
    ton_dil, ton_bot, ton_planta = S("ton_desmonte_dilucion"), S("ton_desmonte_botadero"), S("ton_planta")
    metal_planta, fino_g = S("metal_planta_g"), S("fino_g")
    insitu_min = float(sum(f["ton_insitu"] * di for f, di in zip(fr, d) if f["es_mineral"]))
    lineas = {k: float(sum(f["costos"][k] * di for f, di in zip(fr, d))) for k in LINEAS_COSTO}
    costo_var = float(sum(lineas.values()))
    ingreso = S("ingreso")
    contrib = ingreso - costo_var
    fijo_eq, fijo_mina = co["costo_equipos_mes"] / dias, p["costo_fijo_mina_mes_usd"] / dias
    # --- balances (masa y contenido metálico); error relativo máximo
    err_masa = abs(ton_manip - (ton_min + ton_dil + ton_bot))
    err_metal_diseno = abs(S("metal_diseno_g") - (S("metal_extraido_mineral_g") + S("metal_perdido_g") + S("metal_botadero_g")))
    err_metal_planta = abs(metal_planta - (S("metal_extraido_mineral_g") + sum(
        f["ton_desmonte_dilucion"] * di for f, di in zip(fr, d)) * p["ley_desmonte_gt"]))
    err_fino = max(0.0, -(metal_planta - fino_g))               # el relave no puede ser negativo
    esc_m = max(1.0, ton_manip, S("metal_diseno_g"))
    balance_ok = bool(max(err_masa, err_metal_diseno, err_metal_planta, err_fino) <= 1e-9 * esc_m)
    return dict(
        ton_manipuladas=ton_manip, ton_mineral=ton_min, ton_desmonte_dilucion=ton_dil, ton_desmonte_botadero=ton_bot,
        ton_desmonte=ton_dil + ton_bot, ton_planta=ton_planta, ton_insitu_mineral=insitu_min,
        ley_diluida=metal_planta / ton_planta if ton_planta > 0 else 0.0,
        ley_diseno=(S("metal_diseno_g") - S("metal_botadero_g")) / insitu_min if insitu_min > 0 else 0.0,
        dilucion_global_pct=(ton_dil / ton_planta * 100) if ton_planta > 0 else 0.0,
        recuperacion_minera_pct=(ton_min / insitu_min * 100) if insitu_min > 0 else 0.0,
        recuperacion_metalurgica_pct=p["recuperacion_pct"],
        metal_diseno_g=S("metal_diseno_g"), metal_perdido_g=S("metal_perdido_g"), metal_planta_g=metal_planta,
        metal_botadero_g=S("metal_botadero_g"), fino_g=fino_g, relave_g=metal_planta - fino_g, fino_oz=fino_g / G_POR_OZ,
        ingreso=ingreso, costos_variables=lineas, costo_variable=costo_var, contribucion=contrib,
        costo_fijo_equipos=fijo_eq, costo_fijo_mina=fijo_mina, costo_total=costo_var + fijo_eq + fijo_mina,
        margen_neto=contrib - fijo_eq - fijo_mina,
        costo_usd_t_mineral=(costo_var + fijo_eq + fijo_mina) / ton_min if ton_min > 0 else 0.0,
        costo_usd_t_manipulada=(costo_var + fijo_eq + fijo_mina) / ton_manip if ton_manip > 0 else 0.0,
        balance_ok=balance_ok)


def resolver(datos, objetivo="toneladas", tiempo_limite=TIEMPO_LIMITE_S):
    """Resuelve la relajación continua (precios sombra) y el modelo entero (plan final)."""
    m = _modelo_lineal(datos, objetivo)              # valida los datos
    co, fr, F, dias = m["co"], m["fr"], m["F"], m["dias"]
    c, A, b, lb, ub, nombres, tipos = m["c"], m["A"], m["b"], m["lb"], m["ub"], m["nombres"], m["tipos"]
    if np.any(lb > ub + 1e-9):
        diag = diagnosticar_factibilidad(datos, objetivo)
        raise ErrorFactibilidad("Las metas de desarrollo no se pueden cumplir:\n" + "\n".join(diag["problemas"]), diag)

    lp = linprog(-c, A_ub=A, b_ub=b, bounds=list(zip(lb, ub)), method="highs")
    if not lp.success:
        if getattr(lp, "status", None) == 2:
            diag = diagnosticar_factibilidad(datos, objetivo)
            raise ErrorFactibilidad("No existe un plan factible: las metas de desarrollo (avance mínimo) no se pueden "
                                    "cumplir con las capacidades disponibles.\n" + "\n".join(diag["problemas"]), diag)
        raise ErrorSolucion("El solucionador continuo (HiGHS) no encontró solución: " + str(lp.message))
    x_lp, duales, duales_cota = lp.x, -lp.ineqlin.marginals, -lp.upper.marginals
    obj_lp = float(-lp.fun)

    x_int, solver = _resolver_entero(c, A, b, ub, obj_lp, tiempo_limite, lb)
    solver["lp_estado"] = "ÓPTIMO (relajación continua)"

    uso_lp, uso_int = A @ x_lp, A @ x_int
    restricciones = []
    for i, nom in enumerate(nombres):
        cap_m = b[i]
        util = lambda u: (u / cap_m) if cap_m > EPS else (1.0 if u > EPS else 0.0)
        restricciones.append(dict(
            nombre=nom, tipo=tipos[i], capacidad=cap_m / dias, uso_lp=uso_lp[i] / dias, uso_int=uso_int[i] / dias,
            util_lp=util(uso_lp[i]), util_int=util(uso_int[i]), holgura_lp=(cap_m - uso_lp[i]) / dias,
            dual=max(0.0, float(duales[i])) * dias,                  # por hora-equipo adicional POR DÍA (solo relajación)
            activa_lp=bool(cap_m > EPS and uso_lp[i] >= cap_m * (1 - TOL_REL)),
            activa_int=bool(cap_m > EPS and uso_int[i] >= cap_m * (1 - TOL_REL)),
            comparte_scoop=bool(co["scoop_limpia"] and nom in ("Carguío", "Limpieza"))))

    plan = []
    for k, f in enumerate(fr):
        origen = "reserva" if m["ub_res"][k] < m["ub_disp"][k] else "disparos"
        plan.append(dict(
            id=f["id"], nombre=f["nombre"], tipo_labor=f["tipo_labor"], clase=f["clase"],
            ton_disparo=f["ton"], ton_mineral_disparo=f["ton_mineral"],
            d_lp=x_lp[k] / dias, d_int=float(x_int[k]) / dias, d_mes=int(x_int[k]),
            ton_int=f["ton_mineral"] * x_int[k] / dias, ton_lp=f["ton_mineral"] * x_lp[k] / dias,
            ton_manip_int=f["ton"] * x_int[k] / dias,
            ton_desmonte_int=(f["ton_desmonte_dilucion"] + f["ton_desmonte_botadero"]) * x_int[k] / dias,
            ley_diluida=f["ley_diluida"], fino_oz_int=f["fino_oz"] * x_int[k] / dias,
            contribucion_int=f["contribucion"] * x_int[k] / dias,
            margen_int=f["contribucion"] * x_int[k] / dias,       # OBSOLETO: es la CONTRIBUCIÓN del frente; use contribucion_int
            en_cota=bool(duales_cota[k] > EPS), cota_origen=origen, t_ocup=f["t_ocup"], margen_t=f["margen_t"],
            lb_mes=int(lb[k]), ub_mes=int(math.floor(ub[k] + 1e-9)), avance_min_m_mes=f["avance_min_m_mes"],
            avance_m_mes=f["avance"] * float(x_int[k]), reserva_usada_t=f["ton_insitu"] * float(x_int[k]),
            reserva_mineral_t=f["reserva_mineral_t"],
            cumple_avance=bool(f["avance"] * float(x_int[k]) >= f["avance_min_m_mes"] - 1e-9)))

    etapas_r = [r for r in restricciones if r["tipo"] == "etapa" and r["nombre"] != "Limpieza"]
    saturadas = [r for r in etapas_r if r["activa_lp"]]
    # Cuello de EQUIPOS: etapa saturada con mayor precio sombra. Si ninguna está saturada NO se inventa uno por
    # utilización; el análisis conjunto (identificar_limitantes) dice qué restricción limita realmente.
    cuello = max(saturadas, key=lambda r: r["dual"])["nombre"] if saturadas else "Ninguna etapa saturada"

    # --- flota de scoops: horas totales y desglose (plan entero y continuo)
    d_int = x_int / dias
    d_lp = x_lp / dias
    h_carg_int = float(sum(f["h_carg"] * d for f, d in zip(fr, d_int)))
    h_limp_int = float(sum(f["h_limp"] * d for f, d in zip(fr, d_int)))
    scoops = dict(
        n=datos["equipos"]["carguio"]["n"], capacidad_h=co["cap_h"]["carguio"], comparte=co["scoop_limpia"],
        h_carguio=h_carg_int, h_limpieza=h_limp_int if co["scoop_limpia"] else 0.0,
        h_total=h_carg_int + (h_limp_int if co["scoop_limpia"] else 0.0),
        h_limpieza_cuadrilla=0.0 if co["scoop_limpia"] else h_limp_int,
        ton_carguio=float(sum(f["ton_carg"] * d for f, d in zip(fr, d_int))),
        ton_limpieza=float(sum(f["ton_limp"] * d for f, d in zip(fr, d_int))),
        ton_transportadas=float(sum(f["ton"] * d for f, d in zip(fr, d_int))))
    scoops["uso_pct"] = scoops["h_total"] / scoops["capacidad_h"] * 100 if scoops["capacidad_h"] > EPS else 0.0
    scoops["h_total_lp"] = float(sum((f["h_carg"] + (f["h_limp"] if co["scoop_limpia"] else 0)) * d
                                     for f, d in zip(fr, d_lp)))

    agg = _agregar(co, d_int, dias, datos["parametros"])
    if not agg["balance_ok"] or abs(scoops["ton_transportadas"] - agg["ton_manipuladas"]) > 1e-9 * max(1.0, agg["ton_manipuladas"]):
        raise ErrorSolucion("Inconsistencia interna: no cierran los balances de masa o de contenido metálico.")

    costo_fijo_total = agg["costo_fijo_equipos"] + agg["costo_fijo_mina"]
    mag = _magnitud_objetivo(objetivo)
    if objetivo == "margen":
        if abs(solver["valor"] - agg["contribucion"]) > 1e-5 * max(1.0, abs(agg["contribucion"])):
            raise ErrorSolucion("Inconsistencia interna: el valor del solucionador no coincide con la contribución del plan.")
        solver["valor_margen_neto"] = solver["valor"] - costo_fijo_total
        solver["cota_margen_neto"] = solver["cota"] - costo_fijo_total
        solver["cota_relajacion_margen_neto"] = solver["cota_relajacion"] - costo_fijo_total
        solver["brecha_rel_margen_neto"] = solver["brecha_abs"] / max(1.0, abs(solver["valor_margen_neto"]))
    else:
        for k_ in ("valor_margen_neto", "cota_margen_neto", "cota_relajacion_margen_neto", "brecha_rel_margen_neto"):
            solver[k_] = None
    solver["magnitud"], solver["unidad"] = mag["solver"], mag["solver_unidad"]
    solver["costo_fijo_total"] = costo_fijo_total
    res = dict(
        objetivo=objetivo, H=co["H"], dias=dias, coef=co, plan=plan, restricciones=restricciones, solver=solver,
        scoops=scoops, agregados=agg,
        ton_int=float(sum(p_["ton_int"] for p_ in plan)), ton_lp=float(sum(p_["ton_lp"] for p_ in plan)),
        ton_manip_int=agg["ton_manipuladas"],
        # --- economía explícita (S/día): contribución ≠ margen neto
        contribucion_int=float(sum(p_["contribucion_int"] for p_ in plan)),
        costo_fijo_equipos=agg["costo_fijo_equipos"], costo_fijo_mina=agg["costo_fijo_mina"],
        costo_fijo_total=costo_fijo_total, margen_neto_int=agg["margen_neto"], margen_int=agg["margen_neto"],
        disparos_int=float(sum(p_["d_int"] for p_ in plan)), disparos_mes=int(sum(p_["d_mes"] for p_ in plan)),
        cuello=cuello, hay_etapa_saturada=bool(saturadas), limpieza_scoop=co["scoop_limpia"],
        activas_lp=[r["nombre"] for r in restricciones if r["activa_lp"]],
        activas_int=[r["nombre"] for r in restricciones if r["activa_int"]],
        casi_int=[r["nombre"] for r in restricciones if r["capacidad"] > EPS and r["util_int"] >= 0.97 and not r["activa_int"]],
        obj_lp=obj_lp, obj_int=solver["valor"], alcance=ALCANCE_MODELO,
        obj_magnitud=mag["solver"], obj_unidad=mag["solver_unidad"],
        obj_lp_margen_neto=(obj_lp - costo_fijo_total) if objetivo == "margen" else None,
        obj_int_margen_neto=(solver["valor"] - costo_fijo_total) if objetivo == "margen" else None,
        comparacion_magnitud=mag["comparacion"], comparacion_unidad=mag["comparacion_unidad"],
        advertencias=advertencias_datos(datos), huella=huella_datos(datos, objetivo))
    return res


def _lp_obj(m, b=None, lb=None, ub=None):
    """Valor óptimo de la relajación continua con parte del modelo modificada (análisis de sensibilidad)."""
    r = linprog(-m["c"], A_ub=m["A"], b_ub=m["b"] if b is None else b,
                bounds=list(zip(m["lb"] if lb is None else lb, m["ub"] if ub is None else ub)), method="highs")
    return float(-r.fun) if r.success else None


def identificar_limitantes(datos, res, relajacion=0.10):
    """Evalúa CONJUNTAMENTE equipos, ocupación de frentes, límites de disparos y reservas.

    Para cada restricción se relaja un 10 % (parámetro 'relajacion') y se resuelve de nuevo la relajación continua; la que
    más aumenta el objetivo es el limitante principal. No se elige por mayor utilización: una restricción con
    uso alto pero sin efecto sobre el objetivo no limita. Las metas de avance mínimo se reportan aparte, como
    obligaciones (costo de oportunidad), no como limitantes.
    """
    m = _modelo_lineal(datos, res["objetivo"])
    base = _lp_obj(m)
    unidad = "t/día" if res["objetivo"] == "toneladas" else "S/día"
    magnitud = _magnitud_objetivo(res["objetivo"])["solver"]
    # Con costos fijos constantes, Δ contribución = Δ margen neto: la ganancia en S/día es la misma; el porcentaje se
    # expresa sobre el margen neto (la magnitud económica) y es None si esa base es 0.
    base_pct = base if res["objetivo"] == "toneladas" else res["obj_lp_margen_neto"]
    filas = []
    comparte = res["limpieza_scoop"]
    por_nombre = {r["nombre"]: r for r in res["restricciones"]}
    for i, nom in enumerate(m["nombres"]):
        if comparte and nom == "Limpieza":
            continue
        r = por_nombre[nom]
        tipo = "Equipos (etapa)" if m["tipos"][i] == "etapa" else "Ocupación de frente"
        if m["b"][i] <= EPS:
            gan = None
        else:
            b2 = m["b"].copy(); b2[i] *= 1 + relajacion
            v = _lp_obj(m, b=b2)
            gan = (v - base) if v is not None else None
        filas.append(dict(nombre=nom, tipo=tipo, activa=r["activa_lp"], uso_pct=r["util_lp"] * 100, dual=r["dual"],
                          ganancia=gan or 0.0))
    for k, f in enumerate(m["fr"]):
        for tag, etiq in (("disp", "Límite de disparos"), ("res", "Reserva / límite de explotación")):
            propia, otra = (m["ub_disp"][k], m["ub_res"][k]) if tag == "disp" else (m["ub_res"][k], m["ub_disp"][k])
            ub2 = m["ub"].copy()
            ub2[k] = min(propia * (1 + relajacion), otra)         # solo se relaja ESA cota; la otra sigue vigente
            v = _lp_obj(m, ub=ub2)
            gan = (v - base) if v is not None else 0.0
            fija_tope = propia <= otra + 1e-9                     # esta cota es la que fija el tope efectivo
            usado = res["plan"][k]["d_lp"] * m["dias"]
            filas.append(dict(nombre=f"{etiq} {f['id']}", tipo=etiq, activa=bool(fija_tope and usado >= m["ub"][k] - 1e-6),
                              uso_pct=(usado / m["ub"][k] * 100) if m["ub"][k] > 0 else 0.0, dual=0.0,
                              ganancia=max(0.0, gan)))
    filas.sort(key=lambda x: -x["ganancia"])
    for x in filas:
        x["ganancia_rel_pct"] = _variacion_pct(base_pct + x["ganancia"], base_pct) if base_pct is not None else None
        x["unidad"] = unidad
    # --- obligaciones de avance mínimo (costo de oportunidad de la meta)
    obligaciones = []
    if np.any(m["lb"] > 0):
        libre = _lp_obj(m, lb=np.zeros(m["F"]))
        for k, f in enumerate(m["fr"]):
            if m["lb"][k] > 0:
                lb2 = m["lb"].copy(); lb2[k] = 0.0
                v = _lp_obj(m, lb=lb2)
                obligaciones.append(dict(
                    nombre=f"Avance mínimo {f['id']}", frente=f["id"], disparos_min=int(m["lb"][k]),
                    metros_min=f["avance_min_m_mes"], disparos_plan=res["plan"][k]["d_mes"],
                    activa=bool(res["plan"][k]["d_lp"] * m["dias"] <= m["lb"][k] + 1e-6),
                    costo_oportunidad=max(0.0, (v - base)) if v is not None else 0.0))
        total_costo = max(0.0, (libre - base)) if libre is not None else 0.0
    else:
        total_costo = 0.0
    principal = next((x for x in filas if x["ganancia"] > 1e-9), None)
    return dict(filas=filas, obligaciones=obligaciones, costo_obligaciones=total_costo, principal=principal,
                relajacion=relajacion, base=base, unidad=unidad, magnitud=magnitud,
                base_margen_neto=res["obj_lp_margen_neto"])


# ---------------------------------------------------------------------------
# 5. Análisis: ampliación por etapa, economía incremental + recomendaciones
# ---------------------------------------------------------------------------
def _variacion_pct(valor, base):
    """Variación porcentual de 'valor' respecto de 'base' con signo correcto para bases negativas.

    (valor − base) / |base| · 100: una mejora siempre es positiva aunque la base sea negativa.
    Si la base es 0 el porcentaje no está definido y devuelve None (la variación absoluta sí se informa).
    """
    if base is None or valor is None or abs(base) < 1e-12:
        return None
    return (valor - base) / abs(base) * 100.0


def _valor_obj(res):
    """Magnitud con la que se COMPARAN corridas/escenarios: toneladas de mineral o MARGEN NETO (nunca la contribución).

    El optimizador de cada corrida maximiza la contribución, que equivale a maximizar el margen neto porque los costos
    fijos son constantes dentro de la corrida; entre corridas con distinto equipo los costos fijos cambian, por eso se
    compara el margen neto.
    """
    return res["ton_int"] if res["objetivo"] == "toneladas" else res["margen_neto_int"]


def _magnitud_objetivo(objetivo):
    """(nombre, unidad) de lo que maximiza el solver y de lo que se compara entre escenarios."""
    if objetivo == "toneladas":
        return dict(solver="Mineral aprovechable", solver_unidad="t/día", comparacion="Mineral aprovechable",
                    comparacion_unidad="t/día")
    return dict(solver="Contribución (ingresos − costos variables, antes de costos fijos)", solver_unidad="S/día",
                comparacion="Margen neto (contribución − costos fijos de equipos y de mina)", comparacion_unidad="S/día")


def equipo_adicional(datos, objetivo, res_base):
    """Ganancia al agregar 1 equipo en cada etapa (re-optimizando). None = no aplica o no verificada como óptima."""
    base = _valor_obj(res_base)
    comparte = res_base["limpieza_scoop"]
    out = {}
    for et in ETAPAS:
        if et == "limpieza" and comparte:        # la limpieza usa los scoops de "Carguío"
            out[et] = None
            continue
        try:
            r = resolver(aplicar_ajustes(datos, {"nombre": f"+1 {et}", "dN": {et: 1}}), objetivo)
        except (ErrorSolucion, ErrorDeValidacion):
            out[et] = None
            continue
        out[et] = (_valor_obj(r) - base) if r["solver"]["optima"] and res_base["solver"]["optima"] else None
    return out


def _opciones_ampliacion(comparte):
    ops = [(f"+1 {NOMBRE_ETAPA[et]}", {et: 1}) for et in ETAPAS if not (et == "limpieza" and comparte)]
    ops += [("+1 Perforación +1 Carguío", {"perforacion": 1, "carguio": 1}),
            ("+1 Perforación +1 Voladura", {"perforacion": 1, "voladura": 1})]
    return ops


def comparar_ampliaciones(datos, objetivo, res_base):
    """Compara ampliaciones de flota: producción adicional, costo adicional y margen incremental (S/día).

    Costo adicional = Δ costos variables (incluido el general) + Δ costo mensual de los equipos agregados.
    Margen incremental = Δ ingresos − costo adicional = Δ margen neto del plan re-optimizado.
    El costo de cada línea se cuenta una sola vez (no hay doble contabilización con el costo general).
    """
    a0 = res_base["agregados"]
    filas = []
    for nombre, dN in _opciones_ampliacion(res_base["limpieza_scoop"]):
        try:
            r = resolver(aplicar_ajustes(datos, {"nombre": nombre, "dN": dN}), objetivo)
        except (ErrorSolucion, ErrorDeValidacion) as e:
            filas.append(dict(nombre=nombre, dN=dN, valida=False, motivo=str(e)))
            continue
        a = r["agregados"]
        d_prod = a["ton_mineral"] - a0["ton_mineral"]
        d_ing = a["ingreso"] - a0["ingreso"]
        d_cvar = a["costo_variable"] - a0["costo_variable"]
        d_cfijo = a["costo_fijo_equipos"] - a0["costo_fijo_equipos"]
        d_cost = d_cvar + d_cfijo
        filas.append(dict(
            nombre=nombre, dN=dN, valida=True, optima=bool(r["solver"]["optima"] and res_base["solver"]["optima"]),
            delta_obj=_valor_obj(r) - _valor_obj(res_base), delta_mineral=d_prod,
            delta_manipulado=a["ton_manipuladas"] - a0["ton_manipuladas"], delta_fino_oz=a["fino_oz"] - a0["fino_oz"],
            delta_ingreso=d_ing, delta_costo_variable=d_cvar, delta_costo_equipos=d_cfijo, costo_adicional=d_cost,
            delta_contribucion=a["contribucion"] - a0["contribucion"],
            delta_margen_neto=a["margen_neto"] - a0["margen_neto"],
            margen_incremental=d_ing - d_cost,
            costo_por_t_adicional=(d_cost / d_prod) if d_prod > 1e-9 else None))
    validas = [f for f in filas if f["valida"] and f["optima"]]
    mejor_prod = max(validas, key=lambda f: f["delta_mineral"]) if validas else None
    mejor_eco = max(validas, key=lambda f: f["margen_incremental"]) if validas else None
    return dict(filas=filas, mejor_productiva=mejor_prod if mejor_prod and mejor_prod["delta_mineral"] > 1e-6 else None,
                mejor_economica=mejor_eco if mejor_eco and mejor_eco["margen_incremental"] > 1e-6 else None)


def recomendaciones(datos, res, adicional):
    """Recomendaciones automáticas. NUNCA sugiere reducir tiempos de seguridad ni técnicos obligatorios."""
    es_t = res["objetivo"] == "toneladas"
    unidad = "t/día" if es_t else "S/día de contribución"          # magnitud que maximiza el solver (relajación continua)
    unidad_cmp = "t/día" if es_t else "S/día de margen neto"        # magnitud con que se comparan corridas re-optimizadas
    eq = datos["equipos"]
    sv = res["solver"]
    out = []
    if not sv["optima"]:
        out.append(f"ADVERTENCIA DEL SOLUCIONADOR: {sv['estado']}. Brecha de optimalidad {sv['brecha_rel'] * 100:.4f} %. "
                   f"El plan es factible pero no está probado como óptimo.")
    for av in res.get("advertencias", []):
        out.append("AVISO DE DATOS: " + av)
    etapas = [r for r in res["restricciones"] if r["tipo"] == "etapa"]
    por_nombre = {NOMBRE_ETAPA[e]: e for e in ETAPAS}

    lim = res.get("limitantes")
    if lim and lim["principal"]:
        pr = lim["principal"]
        out.append(f"LIMITANTE PRINCIPAL (análisis conjunto de equipos, ocupación de frentes, límites de disparos y reservas): "
                   f"{pr['nombre']} [{pr['tipo']}]. Relajarla {lim['relajacion']:.0%} aumentaría el objetivo de la relajación "
                   f"continua en +{pr['ganancia']:,.1f} {unidad} ({pr['ganancia_rel_pct']:.2f} %). No se elige por mayor utilización.")
        otros = [f"{x['nombre']} (+{x['ganancia']:,.1f})" for x in lim["filas"][1:5] if x["ganancia"] > 1e-9]
        if otros:
            out.append("Otras restricciones limitantes por orden de efecto: " + ", ".join(otros) + ".")
    if res["hay_etapa_saturada"]:
        out.append(f"CUELLO DE BOTELLA DE EQUIPOS (relajación continua): {res['cuello']}, con el uso de capacidad en el 100 %.")
    else:
        out.append("Ninguna etapa de equipos está saturada: el plan está limitado por la ocupación de los frentes, por "
                   "los límites de disparos o por las reservas.")

    validos = [(e, g) for e, g in adicional.items() if g is not None]
    mejor = sorted(validos, key=lambda kv: -kv[1])
    if mejor and mejor[0][1] > 1e-6:
        et, g = mejor[0]
        if es_t:
            out.append(f"MEJOR AMPLIACIÓN PRODUCTIVA (sin considerar costos incrementales): agregar 1 unidad de "
                       f"«{eq[et]['equipo']}» ({NOMBRE_ETAPA[et]}) aumentaría el objetivo en +{g:,.0f} {unidad_cmp} "
                       f"(re-optimizando el plan entero).")
        else:
            out.append(f"MEJOR AMPLIACIÓN SEGÚN EL OBJETIVO ECONÓMICO: agregar 1 unidad de «{eq[et]['equipo']}» "
                       f"({NOMBRE_ETAPA[et]}) cambiaría el {unidad_cmp.replace('S/día de ', '')} en +{g:,.0f} S/día, ya descontado el "
                       f"costo mensual de la unidad (re-optimizando el plan entero).")
        otros = [f"{NOMBRE_ETAPA[e]} (+{v:,.0f})" for e, v in mejor[1:] if v > 1e-6]
        if otros:
            out.append("Otras ampliaciones que también aportan: " + ", ".join(otros) + ".")
    elif validos:
        out.append("Agregar un equipo adicional en una sola etapa no aumenta la producción: la ampliación debe ser "
                   "conjunta (varias etapas) o liberar ocupación de frentes." if es_t else
                   "Ninguna ampliación de una sola etapa aumenta el margen neto: el costo de la unidad adicional supera "
                   "lo que aporta; evalúe ampliaciones conjuntas o liberar ocupación de frentes.")
    if es_t:
        out.append("El ranking de ampliación productiva no incluye costos de inversión ni de operación de los equipos "
                   "adicionales; la comparación económica se presenta aparte.")
    amp = res.get("ampliaciones")
    if amp:
        me = amp["mejor_economica"]
        if me:
            out.append(f"MEJOR AMPLIACIÓN ECONÓMICA (margen incremental): «{me['nombre']}»: {me['delta_mineral']:+,.1f} t/día de "
                       f"mineral, costo adicional {me['costo_adicional']:,.0f} S/día y margen incremental "
                       f"{me['margen_incremental']:+,.0f} S/día.")
        else:
            out.append("Ninguna de las ampliaciones evaluadas genera margen incremental positivo con los costos actuales.")

    act_lp = [r for r in res["restricciones"] if r["activa_lp"]]
    act_int = [r for r in res["restricciones"] if r["activa_int"]]
    out.append("RESTRICCIONES ACTIVAS EN LA RELAJACIÓN CONTINUA (con precio sombra): " +
               (", ".join(f"{r['nombre']} ({r['dual']:.2f} {unidad} por h-equipo/día)" for r in act_lp) or "ninguna") +
               ". Los precios sombra solo son válidos en la relajación continua.")
    out.append("RESTRICCIONES ACTIVAS EN EL MODELO ENTERO (plan final): " +
               (", ".join(r["nombre"] for r in act_int) or "ninguna") +
               ". En el modelo entero no existen precios sombra; la lista puede diferir de la anterior." +
               (" Casi activas (uso ≥ 97 %): " + ", ".join(res["casi_int"]) + "." if res["casi_int"] else ""))
    for r in sorted((r for r in etapas if r["activa_lp"]), key=lambda r: -r["dual"]):
        et = por_nombre[r["nombre"]]
        gan = r["dual"] * res["H"] * eq[et]["df"] * eq[et]["ut"]
        out.append(f"{r['nombre']}: saturada en la relajación continua; cota superior de aporte por equipo adicional "
                   f"≈ {gan:,.0f} {unidad} (la mejora real, re-optimizada, puede ser menor).")

    # --- desarrollo, reservas, dilución
    obl = (lim or {}).get("obligaciones", [])
    for o in obl:
        out.append(f"AVANCE MÍNIMO {o['frente']}: {o['metros_min']:g} m/mes exigen ≥ {o['disparos_min']} disparos/mes; el plan programa "
                   f"{o['disparos_plan']}. Cumplir esta meta cuesta {o['costo_oportunidad']:,.1f} {unidad} en la relajación continua.")
    topes = [f"{p_['id']} ({'reserva' if p_['cota_origen'] == 'reserva' else 'máximo de disparos'})"
             for p_ in res["plan"] if p_["en_cota"]]
    if topes:
        out.append("Frentes en su tope superior de disparos: " + ", ".join(topes) + ". " +
                   ("Si el tope es la reserva, agregar equipos no ayuda: se requiere incorporar reservas o ampliar el límite de "
                    "explotación. " if any(p_["en_cota"] and p_["cota_origen"] == "reserva" for p_ in res["plan"]) else
                    "Habilitar más accesos o frentes en paralelo permitiría más disparos."))
    ag = res["agregados"]
    if ag["ton_planta"] > 0:
        out.append(f"MINERAL Y LEYES: se manipulan {ag['ton_manipuladas']:,.0f} t/día; mineral aprovechable {ag['ton_mineral']:,.0f} t/día, "
                   f"desmonte {ag['ton_desmonte']:,.0f} t/día; ley de diseño {ag['ley_diseno']:.2f} g/t → ley diluida "
                   f"{ag['ley_diluida']:.2f} g/t; dilución {ag['dilucion_global_pct']:.1f} %, recuperación minera "
                   f"{ag['recuperacion_minera_pct']:.1f} %, recuperación metalúrgica {ag['recuperacion_metalurgica_pct']:.1f} %.")

    sc = res["scoops"]
    if sc["comparte"]:
        out.append(f"FLOTA DE SCOOPS ({sc['n']} unidad(es)): uso total {sc['uso_pct']:.0f} % de {sc['capacidad_h']:.1f} h/día "
                   f"= carguío {sc['h_carguio']:.2f} h/día + limpieza {sc['h_limpieza']:.2f} h/día. "
                   f"Balance de masas: carguío {sc['ton_carguio']:,.0f} t/día + limpieza {sc['ton_limpieza']:,.0f} t/día "
                   f"= {sc['ton_transportadas']:,.0f} t/día transportadas.")
    ociosas = [r["nombre"] for r in etapas if r["util_int"] < 0.60 and not (r["comparte_scoop"] and r["nombre"] == "Limpieza")]
    if ociosas:
        out.append("Capacidad ociosa (< 60 % de uso): " + ", ".join(ociosas) +
                   ". No conviene ampliar estas etapas; se pueden reasignar equipos o personal.")
    ocup = [r for r in res["restricciones"] if r["tipo"] == "frente" and r["activa_int"]]
    if ocup:
        out.append("Frentes cuya ocupación limita el plan entero: " + ", ".join(r["nombre"] for r in ocup) + ".")
        out.append("Los tiempos de seguridad (ventilación, reingreso, desatado, curado del relleno) y los técnicos "
                   "obligatorios (habilitación) se mantienen fijos. Para liberar ocupación se pueden evaluar "
                   "acciones sobre los tiempos improductivos (traslados, esperas, maniobras), actividades en paralelo "
                   "permitidas por el diseño y mayor rendimiento de los equipos.")
    dif = res["obj_lp"] - res["obj_int"]
    if dif > 5 and res["objetivo"] == "toneladas":
        out.append(f"Diferencia por disparos enteros: {dif:,.0f} t/día respecto a la solución continua ({res['ton_lp']:,.0f} t/día).")
    out.append(ALCANCE_MODELO)
    return out


def analizar(datos, objetivo="toneladas"):
    res = resolver(datos, objetivo)
    res["limitantes"] = identificar_limitantes(datos, res)
    res["ampliaciones"] = comparar_ampliaciones(datos, objetivo, res)
    singles = {f["dN"] and next(iter(f["dN"])): f for f in res["ampliaciones"]["filas"]
               if f["valida"] and len(f["dN"]) == 1}
    res["adicional"] = {et: (singles[et]["delta_obj"] if et in singles and singles[et]["optima"] else None) for et in ETAPAS}
    res["recomendaciones"] = recomendaciones(datos, res, res["adicional"])
    return res


def traza_calculo(datos, res=None):
    """Texto con la TRAZABILIDAD de los cálculos: cada magnitud con su fórmula y los números del caso actual."""
    exigir_datos_validos(datos)
    co = coeficientes(datos)
    p = datos["parametros"]
    dias = p["dias_mes"]
    L = ["TRAZABILIDAD DE LOS CÁLCULOS  (cada magnitud con su fórmula y sus números)", "=" * 78, "",
         f"Horas efectivas por día  H = {p['guardias_dia']:g} guardias × {p['horas_efectivas_guardia']:g} h = {co['H']:g} h",
         "Capacidad por etapa  Cap_i = N_i · H · DF_i · UT_i   (horas-equipo/día):"]
    for et in ETAPAS:
        e = datos["equipos"][et]
        L.append(f"   {NOMBRE_ETAPA[et]:<11s} = {e['n']:g} · {co['H']:g} · {e['df']:g} · {e['ut']:g} = {co['cap_h'][et]:.3f} h/día"
                 + ("   (limpieza comparte la flota de scoops)" if et == "limpieza" and co["scoop_limpia"] else ""))
    L += ["", f"Costo mensual de equipos = Σ N_i · costo_mes_i = {co['costo_equipos_mes']:,.0f} S/mes "
              f"→ {co['costo_equipos_mes'] / dias:,.0f} S/ por día operativo ({dias:g} días)", ""]
    for f, fd in zip(co["frentes"], datos["frentes"]):
        D, Rm = fd["dilucion_pct"] / 100, fd["recuperacion_minera_pct"] / 100
        r = p["pct_limpieza_final"] / 100
        L += [f"FRENTE {f['id']} · {f['nombre']}  [{f['tipo_labor']}]  → se clasifica como {f['clase'].upper()}", "-" * 78,
              f"  Geometría      : {fd['ancho_m']:g} m × {fd['alto_m']:g} m × avance ({fd['long_taladro_m']:g} m × {fd['eficiencia_avance']:g} = "
              f"{f['avance']:.3f} m) = {f['vol']:.3f} m³/disparo",
              f"  Diseño in situ : O0 = {f['vol']:.3f} m³ × {fd['densidad_t_m3']:g} t/m³ = {f['ton_insitu']:.2f} t/disparo; "
              f"metal de diseño = O0 × {fd['ley_au_gt']:g} g/t = {f['metal_diseno_g']:.1f} g Au",
              f"  Ley de corte   : ley diluida si fuese mineral = (1−D)·g + D·g_desm = (1−{D:.3f})×{fd['ley_au_gt']:g} + {D:.3f}×{p['ley_desmonte_gt']:g} "
              f"= {(1 - D) * fd['ley_au_gt'] + D * p['ley_desmonte_gt']:.3f} g/t  "
              f"{'≥' if f['es_mineral'] else '<'} ley de corte {p['ley_corte_gt']:g} g/t → {f['clase']}"]
        if f["es_mineral"]:
            L += [f"  Mineral        : O = Rm · O0 = {Rm:.3f} × {f['ton_insitu']:.2f} = {f['ton_mineral']:.2f} t   (recuperación minera {fd['recuperacion_minera_pct']:g} %)",
                  f"  Desmonte dilución: W = O · D/(1−D) = {f['ton_mineral']:.2f} × {D:.3f}/{1 - D:.3f} = {f['ton_desmonte_dilucion']:.2f} t   (dilución D = W/(O+W) = {fd['dilucion_pct']:g} %)"]
        else:
            L.append(f"  Desmonte       : todo el disparo ({f['ton_insitu']:.2f} t) va a botadero; no hay mineral ni dilución que calcular")
        L += [f"  MANIPULADO     : M = O + W (+ botadero) = {f['ton']:.2f} t/disparo   ← base de carguío, transporte y costos por tonelada",
              f"  Metal a planta : O·g + W·g_desm = {f['metal_planta_g']:.1f} g → ley diluida {f['ley_diluida']:.3f} g/t; "
              f"pérdida minera = (1−Rm)·O0·g = {f['metal_perdido_g']:.1f} g",
              f"  Fino           : {f['metal_planta_g']:.1f} g × recuperación metalúrgica {p['recuperacion_pct']:g} % / 31.1035 = {f['fino_oz']:.3f} oz/disparo",
              f"  Carguío/limpieza: (1−r)·M = {f['ton_carg']:.2f} t y r·M = {f['ton_limp']:.2f} t (r = {r:.3f}); ciclo del scoop = {f['ciclo_scoop_min']:.2f} min "
              f"→ {f['h_carg']:.3f} h + {f['h_limp']:.3f} h",
              "  Horas-equipo   : " + ", ".join(f"{NOMBRE_ETAPA[e]} {f['h'][e]:.3f}" for e in ETAPAS) + "  (h/disparo)",
              "  Ocupación del frente (secuencial): " + "; ".join(f"{k} {v:.3f}" for k, v in f["secuencial"].items() if v > 0),
              f"      trabajo = {f['t_trab']:.3f} h; espera de curado = {f['t_espera']:.2f} h × H/24 = {f['t_espera'] * co['H'] / 24:.3f} h; "
              f"ocupación = {f['t_ocup']:.3f} h/disparo",
              f"  Economía       : ingreso = {f['fino_oz']:.3f} oz × {p['precio_oro_usd_oz']:g} = {f['ingreso']:,.0f} S/; costos variables "
              + ", ".join(f"{NOMBRE_LINEA_COSTO[k]} {v:,.0f}" for k, v in f["costos"].items() if v > 0)
              + f" = {f['costo_var']:,.0f}; contribución = {f['contribucion']:,.0f} S/disparo",
              f"  Disparos/mes   : mínimo ⌈{fd['avance_min_m_mes']:g} m / {f['avance']:.3f} m⌉ = {f['lb_disparos']}; máximo por disparos = "
              f"{fd['disparos_max']:g}×{dias:g} = {fd['disparos_max'] * dias:g}; máximo por reserva = ⌊{fd['reserva_mineral_t']:,.0f} t × "
              f"{fd['limite_explotacion_pct']:g} % / {f['ton_insitu']:.2f} t⌋ = {int(f['reserva_disparos_mes'])}", ""]
    if res is not None:
        ag = res["agregados"]
        L += ["PLAN Y BALANCES (por día)", "-" * 78,
              "  Disparos/mes por frente: " + ", ".join(f"{q['id']}={q['d_mes']}" for q in res["plan"]),
              f"  Masa    : manipulado {ag['ton_manipuladas']:.3f} = mineral {ag['ton_mineral']:.3f} + desmonte de dilución "
              f"{ag['ton_desmonte_dilucion']:.3f} + desmonte a botadero {ag['ton_desmonte_botadero']:.3f}  "
              f"{'✔ cierra' if ag['balance_ok'] else '✘ NO CIERRA'}",
              f"  Metal   : diseño {ag['metal_diseno_g']:.1f} g = recuperado en mina + pérdida minera {ag['metal_perdido_g']:.1f} g + botadero "
              f"{ag['metal_botadero_g']:.1f} g; a planta {ag['metal_planta_g']:.1f} g = fino {ag['fino_g']:.1f} g + relaves {ag['relave_g']:.1f} g",
              f"  Margen  : contribución {ag['contribucion']:,.0f} − equipos {ag['costo_fijo_equipos']:,.0f} − fijo de mina "
              f"{ag['costo_fijo_mina']:,.0f} = margen neto {ag['margen_neto']:,.0f} S/día"]
    return "\n".join(L)


# ---------------------------------------------------------------------------
# 6. Escenarios
# ---------------------------------------------------------------------------
def _esc(nombre, dN=None, dDF=0.0, rend=1.0, improd=1.0, oblig=1.0):
    return dict(nombre=nombre, dN=dN or {}, dDF=dDF, rend_mult=rend, t_improd_mult=improd, t_obligatorio_mult=oblig)


ESCENARIOS_BASE = [
    _esc("Base"),
    _esc("+1 jumbo", {"perforacion": 1}),
    _esc("+1 scoop (LHD)", {"carguio": 1}),
    _esc("+1 jumbo +1 LHD", {"perforacion": 1, "carguio": 1}),
    _esc("Disponibilidad +5 pts", dDF=0.05),
    _esc("Rendimientos +10 %", rend=1.10),
    _esc("Improductivos -20 %", improd=0.80),
    _esc("Optimista", {"perforacion": 1, "carguio": 1}, dDF=0.05, rend=1.10, improd=0.90),
    _esc("Pesimista", dDF=-0.05, rend=0.90, improd=1.20, oblig=1.10),
]


def ejecutar_escenarios(datos, escenarios, objetivo="toneladas"):
    """Ejecuta los escenarios. Cada uno se valida; los datos base también."""
    exigir_datos_validos(datos)
    huella = huella_datos(datos, objetivo)
    filas, base = [], None
    for esc in escenarios:
        r = resolver(aplicar_ajustes(datos, esc), objetivo)
        v = _valor_obj(r)
        if base is None:
            base = v
        filas.append(dict(
            nombre=esc["nombre"], ton_int=r["ton_int"], ton_lp=r["ton_lp"],
            # economía explícita (S/día): margen_int = MARGEN NETO; contribucion_int = antes de costos fijos
            margen_int=r["margen_neto_int"], contribucion_int=r["contribucion_int"], costo_fijo_total=r["costo_fijo_total"],
            costo_fijo_equipos=r["costo_fijo_equipos"], costo_fijo_mina=r["costo_fijo_mina"],
            valor_objetivo=v, valor_base=base, objetivo_comparado=r["comparacion_magnitud"],
            objetivo_unidad=r["comparacion_unidad"], delta_abs=v - base,
            disparos=r["disparos_int"], cuello=r["cuello"], optima=r["solver"]["optima"],
            estado=r["solver"]["estado"], brecha_rel=r["solver"]["brecha_rel"],
            mineral=r["ton_int"], manipulado=r["ton_manip_int"], fino_oz=r["agregados"]["fino_oz"],
            margen_neto=r["agregados"]["margen_neto"], costo_total=r["agregados"]["costo_total"],
            delta_pct=_variacion_pct(v, base), huella_base=huella))
    return filas


# ---------------------------------------------------------------------------
# 7. Texto del modelo matemático
# ---------------------------------------------------------------------------
TEXTO_MODELO = """\
MODELO MATEMÁTICO  -  V1.3  (planificación agregada mensual)
============================================================

ALCANCE
  Modelo de planificación AGREGADA MENSUAL: dimensiona horas-equipo y ocupación de frentes para un mes de N días
  operativos. No programa guardias diarias, no asigna equipos individuales a labores ni simula eventos.
  Todos los parámetros de ejemplo son FICTICIOS salvo los marcados «Validado» con su fuente.

CONJUNTOS
  f = 1..F       frentes; cada uno es «Corte y relleno» (CyR) o «Desarrollo» (DES)
  i ∈ {perforación, voladura, carguío, limpieza, transporte, relleno}

VARIABLE DE DECISIÓN
  d_f ∈ ℤ≥0   número de disparos (rounds) por MES en el frente f

1. MATERIAL Y METAL POR DISPARO (V1.3)
  O0_f = V_f · ρ                 toneladas in situ de diseño (V_f = ancho · alto · L · η)
  D_f  = dilución / 100          D = W / (O + W)   (desmonte W sobre el material total mineral + desmonte)
  Rm_f = recuperación minera / 100        (≠ recuperación metalúrgica de la planta)
  g_f  = ley de diseño (g/t);  g_d = ley del desmonte de dilución (g/t);  gc = ley de corte (g/t)

  Ley diluida del frente:   g'_f = (1 − D_f) · g_f + D_f · g_d
  Clasificación:            MINERAL si g'_f ≥ gc;   DESMONTE (todo el material a botadero) si g'_f < gc

  Frente MINERAL:   O_f = Rm_f · O0_f                  mineral recuperado (t)
                    W_f = O_f · D_f / (1 − D_f)        desmonte de dilución (t)
                    M_f = O_f + W_f                    material MANIPULADO (t)
                    metal a planta = O_f · g_f + W_f · g_d
                    metal perdido en mina = (1 − Rm_f) · O0_f · g_f
  Frente DESMONTE:  O_f = 0,  M_f = O0_f,  todo a botadero (metal en botadero = M_f · g_f)

  Fino recuperado (oz) = metal a planta · (recuperación metalúrgica / 100) / 31,1035

  BALANCES (se verifican en cada resolución):
    masa :  O0 = O + (pérdida de mineral) ;   M = O + W (mineral + desmonte)
    metal:  diseño = a planta + perdido en mina + en botadero ;   a planta = fino + relaves

2. HORAS-EQUIPO POR DISPARO (usan el material MANIPULADO M_f)
  T_carg = (1 − r) · M_f ;  T_limp = r · M_f ;  el transporte mueve M_f una sola vez     (r = material remanente)
  perforación : N_taladros · L / rend_perf          voladura : N_taladros / rend_vol
  carguío     : [T_carg / (cuchara · llenado)] · ciclo_scoop / 60
  limpieza    : scoop -> [T_limp / (cuchara · llenado_limp)] · ciclo_scoop / 60 (comparte horas del scoop)
                cuadrilla -> r · V_f / rend_limp
  transporte  : [M_f / (cap_camión · llenado)] · ciclo_viaje / 60
  relleno     : V_f · ratio_relleno / rend_rell
  ciclo_scoop = t_fijo + d_scoop / v_cargado + d_scoop / v_vacío   (min)

3. OCUPACIÓN DEL FRENTE
  Secuenciales (ocupan el frente): perforación, voladura, ventilación y reingreso, desatado, carguío, limpieza,
  improductivos reducibles y, SOLO en CyR, relleno y habilitación. Paralelas: transporte y relleno diferido de DES.
  Espera calendario (sin equipo): curado del relleno (solo CyR).
  T_ocup,f = T_trab,f + T_esp,f · H / 24

4. RECURSOS
  H = guardias/día · horas efectivas/guardia (≤ 24);  N = días operativos por mes
  Cap_i = N_i · H · DF_i · UT_i     (N_i entero;  limpieza con scoop comparte Cap_carguío)

5. FUNCIÓN OBJETIVO
  Productivo:  Max Z = (1/N) · Σ_f O_f · d_f        toneladas de MINERAL aprovechable por día
               (el desmonte NO cuenta como producción, pero SÍ consume horas de equipo)
  Económico:   Max Z = (1/N) · Σ_f contribución_f · d_f   (S/día)   — CONTRIBUCIÓN = ingresos − costos variables
               Los costos fijos CF (equipos + mina, S/día) no dependen de d_f: max contribución ≡ max margen neto
               = contribución − CF dentro de cada corrida. Por eso el solver, su cota y su brecha están en contribución
               (y se informan también en margen neto restando CF). Entre corridas con distinto equipo CF cambia: los
               escenarios y las ampliaciones se COMPARAN siempre por MARGEN NETO.
               Variación % = (valor − base) / |base| · 100 (correcta con base negativa; no definida si la base es 0).

6. RESTRICCIONES
  (1) Capacidad de etapa i:        Σ_f h_if · d_f ≤ N · Cap_i
  (2) Ocupación de frente f:       T_ocup,f · d_f ≤ N · H
  (3) Límites del frente f:        lb_f ≤ d_f ≤ ub_f
        lb_f = ⌈avance_min_m_mes / avance_por_disparo_f⌉                     (meta de desarrollo)
        ub_f = mín( dmax_f · N ,  ⌊reserva_f · límite_explotación_f / O0_f⌋ )   (disparos y reservas)
  (4) Integridad:                  d_f ∈ ℤ

7. MODELO ECONÓMICO (sin doble contabilización)
  Costos VARIABLES (por unidad real que los causa):
    perforación S/m · metros ;  voladura S/taladro · taladros ;  carguío y transporte S/t · M_f ;
    relleno S/m³ · m³ ;  planta S/t · mineral enviado a planta ;  desmonte S/t · t a botadero ;
    general S/t · M_f  (SOLO lo no desglosado arriba: si se itemiza una línea, no se repite aquí)
  Costos FIJOS: equipos = Σ N_i · costo_mensual_i (por unidad y mes);  mina = costo fijo mensual. Se reparten entre N días.
  Ingreso = fino (oz) · precio (S/oz) ;  contribución = ingreso − costos variables
  Margen neto = contribución − costo de equipos − costo fijo de mina
  Ampliación de flota: costo adicional = Δ costo variable + Δ costo mensual de los equipos agregados;
    margen incremental = Δ ingreso − costo adicional  (se re-optimiza el plan con el equipo adicional).

8. TIEMPOS DE SEGURIDAD Y MÍNIMOS TÉCNICOS
  Ventilación, desatado, curado y habilitación NO se reducen en escenarios (multiplicador ≥ 1). Además, cada uno
  tiene un MÍNIMO TÉCNICO configurable (min_t_*): un tiempo por debajo de su mínimo se rechaza. Un mínimo en 0 es
  admisible (modo de equivalencia con V1.2) pero genera el aviso «PROTECCIÓN DESACTIVADA». Los valores por defecto
  son FICTICIOS; el estado de cada parámetro (Ficticio / Validado + fuente) se guarda con la base de datos.

9. RESTRICCIONES LIMITANTES (análisis conjunto)
  Se relaja 10 % cada restricción por separado (capacidad de cada etapa, ocupación de cada frente, límite de
  disparos y reserva de cada frente), se resuelve de nuevo la relajación continua y se ordena por aumento del
  objetivo. No se elige por mayor utilización. Los avances mínimos se informan como obligaciones con su costo de
  oportunidad (diferencia del objetivo al quitar la obligación).

10. FACTIBILIDAD DE METAS DE DESARROLLO
  Si no existe plan con lb_f ≤ d_f ≤ ub_f, se resuelve un PL elástico que mide cuánto falta en cada restricción y se
  informa qué meta es inalcanzable (por reservas, límite de disparos, ocupación o capacidad de equipos).

SOLUCIÓN Y VERIFICACIÓN
  • Relajación continua (PL, HiGHS): cota superior y PRECIOS SOMBRA (solo válidos en la relajación continua).
  • Modelo entero (MILP, HiGHS): plan final; se informa estado, cota y brecha de optimalidad.
  • Se comprueban todas las restricciones (tolerancia relativa 1e-6). Una solución factible no probada óptima se
    muestra como tal; nunca se redondean soluciones continuas para fabricar una entera.
  • Cuello de botella clásico = etapa saturada de la relajación con mayor precio sombra; la LIMITANTE PRINCIPAL se
    obtiene del análisis conjunto (sección 9).
"""
