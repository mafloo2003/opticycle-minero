"""
modelo.py   (V1.2)
==================
Motor matemático del Optimizador del Ciclo de Operaciones Mineras.

    PERFORACIÓN -> VOLADURA -> CARGUÍO -> LIMPIEZA -> TRANSPORTE -> RELLENO

Modelo de PLANIFICACIÓN AGREGADA MENSUAL (programación lineal entera):
  variable    d_f = disparos por mes en el frente f (enteros)
  objetivo    maximizar toneladas/día (o margen US$/día)
  restricciones  capacidad de cada etapa (horas-equipo) + ocupación de cada frente + máximo de disparos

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

from legacy.datos_v1_2 import (ALCANCE_MODELO, CUCHARA_MAX_T, CUCHARA_MIN_T, ETAPAS, NOMBRE_ETAPA,
                        PARAM_CLAVES, PARAMS_IMPRODUCTIVOS, PARAMS_SEGURIDAD_Y_TECNICOS,
                        TIPO_CYR, TIPOS_LABOR, UNIDAD_CUCHARA)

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
    "costo_operativo_usd_t": ("nonneg", "costo operativo"),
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
                          ("dist_scoop_m", "nonneg"), ("disparos_max", "nonneg")]:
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
    c = eq.get("carguio") if isinstance(eq, dict) else None
    if isinstance(c, dict):
        if c.get("unidad") != UNIDAD_CUCHARA:
            err.append(f"Carguío: el rendimiento debe expresarse como capacidad de cuchara en '{UNIDAD_CUCHARA}' "
                       f"(unidad recibida: {c.get('unidad')!r}). Un rendimiento en t/h NO es una capacidad de cuchara.")
        elif _es_num(c.get("rend")) and not CUCHARA_MIN_T <= float(c["rend"]) <= CUCHARA_MAX_T:
            err.append(f"Carguío: la capacidad de cuchara ({c['rend']:g} t) está fuera del rango plausible "
                       f"[{CUCHARA_MIN_T:g}, {CUCHARA_MAX_T:g}] t. ¿Es una productividad en t/h?")
    return err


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
    """Toneladas por disparo, horas-equipo por etapa, ocupación del frente y capacidades."""
    exigir_datos_validos(datos)
    p, eq = datos["parametros"], datos["equipos"]
    H = p["guardias_dia"] * p["horas_efectivas_guardia"]                  # h efectivas por día
    cap_h = {et: eq[et]["n"] * H * eq[et]["df"] * eq[et]["ut"] for et in ETAPAS}
    scoop_limpia = int(round(p["limpieza_con_scoop"])) == 1
    if scoop_limpia:                       # limpieza y carguío comparten la misma flota de scoops
        cap_h["limpieza"] = cap_h["carguio"]
    r = p["pct_limpieza_final"] / 100.0    # fracción de material REMANENTE en el piso
    cuchara = eq["carguio"]["rend"]        # t por cuchara (validado)

    v_carg, v_vac = p["vel_cargado_kmh"] * 1000 / 60, p["vel_vacio_kmh"] * 1000 / 60
    vs_carg, vs_vac = p["vel_scoop_cargado_kmh"] * 1000 / 60, p["vel_scoop_vacio_kmh"] * 1000 / 60

    frentes = []
    for f in datos["frentes"]:
        avance = f["long_taladro_m"] * f["eficiencia_avance"]
        vol = f["ancho_m"] * f["alto_m"] * avance                       # m3 rotos por disparo
        ton = vol * f["densidad_t_m3"]                                  # t rotas por disparo
        # --- balance de masas: ton = ton_carg + ton_limp (sin doble contabilización)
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
        # --- transporte: se mueve TODO el tonelaje roto una sola vez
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

        valor_t = f["ley_au_gt"] * p["recuperacion_pct"] / 100 / G_POR_OZ * p["precio_oro_usd_oz"]
        fr = dict(
            id=f["id"], nombre=f["nombre"], tipo_labor=f["tipo_labor"], avance=avance, vol=vol, ton=ton,
            ton_carg=ton_carg, ton_limp=ton_limp, viajes=viajes, ciclo_viaje_min=ciclo_viaje_min,
            ciclo_scoop_min=ciclo_scoop_min, viajes_scoop_carg=viajes_carg, viajes_scoop_limp=viajes_limp,
            h_carg=h_carg, h_limp=h_limp, h=h, secuencial=secuencial, t_trab=t_trab, t_espera=t_espera,
            t_ocup=t_ocup, valor_t=valor_t, margen_t=valor_t - p["costo_operativo_usd_t"],
            disparos_max=f["disparos_max"])
        for v in list(h.values()) + [t_trab, t_ocup, ton, vol]:         # control interno
            if not math.isfinite(v) or v < 0:
                raise ErrorDeValidacion([f"Coeficiente inválido en el frente {f['id']}: {v}."])
        frentes.append(fr)
    return dict(H=H, cap_h=cap_h, frentes=frentes, scoop_limpia=scoop_limpia, cuchara=cuchara)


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


def verificar_solucion(A, b, ub, x):
    """Verifica que x (entera) cumpla TODAS las restricciones y cotas. Devuelve (ok, max_violación)."""
    x = np.asarray(x, float)
    tol_b = TOL_REL * np.maximum(1.0, np.abs(b))
    viol_rest = np.max(np.maximum(A @ x - b, 0.0) / np.maximum(1.0, np.abs(b))) if len(b) else 0.0
    viol_cota = max(float(np.max(np.maximum(-x, 0.0))), float(np.max(np.maximum(x - ub, 0.0)) / max(1.0, np.max(ub))))
    viol_int = float(np.max(np.abs(x - np.round(x))))
    maxv = float(max(viol_rest, viol_cota, viol_int))
    ok = bool(np.all(A @ x <= b + tol_b) and viol_cota <= TOL_REL and viol_int <= TOL_REL)
    return ok, maxv


def _resolver_entero(c, A, b, ub, cota_lp, tiempo_limite):
    """PL entera con HiGHS. Nunca presenta una solución no probada como óptima."""
    F = len(c)
    t0 = time.perf_counter()
    r = milp(-c, constraints=LinearConstraint(A, -np.inf, b), integrality=np.ones(F),
             bounds=Bounds(np.zeros(F), ub), options={"time_limit": float(tiempo_limite), "mip_rel_gap": 1e-9})
    dt = time.perf_counter() - t0
    status = int(getattr(r, "status", 4))
    mensaje = str(getattr(r, "message", ""))
    x = getattr(r, "x", None)
    if x is None:
        raise ErrorSolucion(f"El solucionador no encontró una solución entera factible. Estado: "
                            f"{ESTADOS_MILP.get(status, status)}. Mensaje: {mensaje}")
    x = np.asarray(x, float)
    if np.max(np.abs(x - np.round(x))) > 1e-6:
        raise ErrorSolucion("El solucionador devolvió valores no enteros para las variables de disparos.")
    xi = np.round(x)
    ok, maxv = verificar_solucion(A, b, ub, xi)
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


def resolver(datos, objetivo="toneladas", tiempo_limite=TIEMPO_LIMITE_S):
    """Resuelve la relajación continua (precios sombra) y el modelo entero (plan final)."""
    if objetivo not in ("toneladas", "margen"):
        raise ErrorDeValidacion([f"Función objetivo desconocida: {objetivo!r} (use 'toneladas' o 'margen')."])
    co = coeficientes(datos)                     # valida los datos
    fr = co["frentes"]
    F = len(fr)
    dias = float(datos["parametros"]["dias_mes"])

    # d_f = disparos por MES (enteros); el objetivo se expresa por DÍA
    c = np.array([f["ton"] / dias if objetivo == "toneladas" else f["margen_t"] * f["ton"] / dias for f in fr])
    A, b, nombres, tipos = [], [], [], []
    for et in ETAPAS:
        A.append([f["h"][et] for f in fr]); b.append(co["cap_h"][et] * dias)
        nombres.append(NOMBRE_ETAPA[et]); tipos.append("etapa")
    for k, f in enumerate(fr):
        fila = [0.0] * F
        fila[k] = f["t_ocup"]
        A.append(fila); b.append(co["H"] * dias)
        nombres.append("Ocupación " + f["id"]); tipos.append("frente")
    A, b = np.array(A, float), np.array(b, float)
    ub = np.array([f["disparos_max"] * dias for f in fr], float)

    lp = linprog(-c, A_ub=A, b_ub=b, bounds=list(zip(np.zeros(F), ub)), method="highs")
    if not lp.success:
        raise ErrorSolucion("El solucionador continuo (HiGHS) no encontró solución: " + str(lp.message))
    x_lp, duales, duales_cota = lp.x, -lp.ineqlin.marginals, -lp.upper.marginals
    obj_lp = float(-lp.fun)

    x_int, solver = _resolver_entero(c, A, b, ub, obj_lp, tiempo_limite)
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
        plan.append(dict(
            id=f["id"], nombre=f["nombre"], tipo_labor=f["tipo_labor"], ton_disparo=f["ton"],
            d_lp=x_lp[k] / dias, d_int=float(x_int[k]) / dias, d_mes=int(x_int[k]),
            ton_int=f["ton"] * x_int[k] / dias, ton_lp=f["ton"] * x_lp[k] / dias,
            margen_int=f["margen_t"] * f["ton"] * x_int[k] / dias,
            en_cota=bool(duales_cota[k] > EPS), t_ocup=f["t_ocup"], margen_t=f["margen_t"]))

    etapas_r = [r for r in restricciones if r["tipo"] == "etapa" and r["nombre"] != "Limpieza"]
    saturadas = [r for r in etapas_r if r["activa_lp"]]
    cuello = (max(saturadas, key=lambda r: r["dual"])["nombre"] if saturadas
              else max(etapas_r, key=lambda r: r["util_lp"])["nombre"])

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

    res = dict(
        objetivo=objetivo, H=co["H"], dias=dias, coef=co, plan=plan, restricciones=restricciones, solver=solver,
        scoops=scoops,
        ton_int=float(sum(p_["ton_int"] for p_ in plan)), ton_lp=float(sum(p_["ton_lp"] for p_ in plan)),
        margen_int=float(sum(p_["margen_int"] for p_ in plan)),
        disparos_int=float(sum(p_["d_int"] for p_ in plan)), disparos_mes=int(sum(p_["d_mes"] for p_ in plan)),
        cuello=cuello, hay_etapa_saturada=bool(saturadas), limpieza_scoop=co["scoop_limpia"],
        activas_lp=[r["nombre"] for r in restricciones if r["activa_lp"]],
        activas_int=[r["nombre"] for r in restricciones if r["activa_int"]],
        casi_int=[r["nombre"] for r in restricciones if r["capacidad"] > EPS and r["util_int"] >= 0.97 and not r["activa_int"]],
        obj_lp=obj_lp, obj_int=solver["valor"], alcance=ALCANCE_MODELO,
        huella=huella_datos(datos, objetivo))
    return res


# ---------------------------------------------------------------------------
# 5. Análisis: ampliación por etapa + recomendaciones
# ---------------------------------------------------------------------------
def _valor_obj(res):
    return res["ton_int"] if res["objetivo"] == "toneladas" else res["margen_int"]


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


def recomendaciones(datos, res, adicional):
    """Recomendaciones automáticas. NUNCA sugiere reducir tiempos de seguridad ni técnicos obligatorios."""
    unidad = "t/día" if res["objetivo"] == "toneladas" else "US$/día"
    eq = datos["equipos"]
    sv = res["solver"]
    out = []
    if not sv["optima"]:
        out.append(f"ADVERTENCIA DEL SOLUCIONADOR: {sv['estado']}. Brecha de optimalidad {sv['brecha_rel'] * 100:.4f} %. "
                   f"El plan es factible pero no está probado como óptimo.")
    etapas = [r for r in res["restricciones"] if r["tipo"] == "etapa"]
    por_nombre = {NOMBRE_ETAPA[e]: e for e in ETAPAS}

    if res["hay_etapa_saturada"]:
        out.append(f"CUELLO DE BOTELLA (relajación continua): {res['cuello']}, con el uso de capacidad en el 100 %.")
    else:
        out.append("Ninguna etapa está saturada: el plan está limitado por la ocupación de los frentes o por el "
                   "máximo de disparos por frente.")

    validos = [(e, g) for e, g in adicional.items() if g is not None]
    mejor = sorted(validos, key=lambda kv: -kv[1])
    if mejor and mejor[0][1] > 1e-6:
        et, g = mejor[0]
        out.append(f"MEJOR AMPLIACIÓN PRODUCTIVA (sin considerar costos incrementales): agregar 1 unidad de "
                   f"«{eq[et]['equipo']}» ({NOMBRE_ETAPA[et]}) aumentaría la producción en +{g:,.0f} {unidad} "
                   f"(re-optimizando el plan entero).")
        otros = [f"{NOMBRE_ETAPA[e]} (+{v:,.0f})" for e, v in mejor[1:] if v > 1e-6]
        if otros:
            out.append("Otras ampliaciones que también aportan: " + ", ".join(otros) + ".")
    elif validos:
        out.append("Agregar un equipo adicional en una sola etapa no aumenta la producción: la ampliación debe ser "
                   "conjunta (varias etapas) o liberar ocupación de frentes.")
    out.append("Esta comparación no incluye costos de inversión ni de operación de los equipos adicionales.")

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
    cota = [p["id"] for p in res["plan"] if p["en_cota"]]
    if cota:
        out.append("Frentes que llegan al máximo de disparos permitido: " + ", ".join(cota) +
                   ". Habilitar más accesos o frentes en paralelo permitiría más disparos.")
    dif = res["obj_lp"] - res["obj_int"]
    if dif > 5 and res["objetivo"] == "toneladas":
        out.append(f"Diferencia por disparos enteros: {dif:,.0f} t/día respecto a la solución continua ({res['ton_lp']:,.0f} t/día).")
    out.append(ALCANCE_MODELO)
    return out


def analizar(datos, objetivo="toneladas"):
    res = resolver(datos, objetivo)
    res["adicional"] = equipo_adicional(datos, objetivo, res)
    res["recomendaciones"] = recomendaciones(datos, res, res["adicional"])
    return res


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
            nombre=esc["nombre"], ton_int=r["ton_int"], ton_lp=r["ton_lp"], margen_int=r["margen_int"],
            disparos=r["disparos_int"], cuello=r["cuello"], optima=r["solver"]["optima"],
            estado=r["solver"]["estado"], brecha_rel=r["solver"]["brecha_rel"],
            delta_pct=(v / base - 1) * 100 if base and base > 0 else 0.0, huella_base=huella))
    return filas


# ---------------------------------------------------------------------------
# 7. Texto del modelo matemático
# ---------------------------------------------------------------------------
TEXTO_MODELO = """\
MODELO MATEMÁTICO  -  V1.2  (planificación agregada mensual)
============================================================

ALCANCE
  Modelo de planificación AGREGADA MENSUAL: dimensiona horas-equipo y ocupación de frentes para un mes de N días
  operativos. No programa guardias diarias, no asigna equipos individuales a labores ni simula eventos.

CONJUNTOS
  f = 1..F       frentes de trabajo; cada uno es «Corte y relleno» (CyR) o «Desarrollo» (DES)
  i ∈ {perforación, voladura, carguío, limpieza, transporte, relleno}

VARIABLE DE DECISIÓN
  d_f ∈ ℤ≥0   número de disparos (rounds) por MES en el frente f

PARÁMETROS DEL FRENTE f
  V_f = ancho · alto · L · η        volumen roto por disparo (m³)           T_f = V_f · ρ     toneladas rotas (t)
  r   = pct_limpieza_final / 100    MATERIAL REMANENTE: fracción de T_f que queda en el piso tras el carguío principal

BALANCE DE MASAS (sin doble contabilización)
  T_carg,f = (1 − r) · T_f          cargado en el carguío principal
  T_limp,f = r · T_f                recogido en la limpieza final
  T_carg,f + T_limp,f = T_f         y el transporte mueve T_f UNA sola vez

HORAS-EQUIPO POR DISPARO h_if
  perforación : N_taladros · L / rend_perf
  voladura    : N_taladros / rend_vol
  carguío     : [T_carg,f / (cuchara · llenado)] · ciclo_scoop_f / 60
  limpieza    : scoop   -> [T_limp,f / (cuchara · llenado_limpieza)] · ciclo_scoop_f / 60   (comparte las horas del scoop)
                cuadrilla -> r · V_f / rend_limp
  transporte  : [T_f / (cap_camión · llenado)] · ciclo_viaje_f / 60
  relleno     : V_f · ratio_relleno_f / rend_rell
  ciclo_scoop_f = t_fijo_scoop + d_scoop_f / v_cargado + d_scoop_f / v_vacío   (min)

CLASIFICACIÓN DE LOS TIEMPOS DEL FRENTE
  Horas-equipo (recursos)  : h_if, limitadas por la capacidad de cada etapa.
  Secuenciales (ocupan el frente): perforación, voladura, ventilación y reingreso (seguridad), desatado (seguridad),
                             carguío, limpieza, improductivos reducibles y, SOLO en CyR, relleno (colocación) y
                             habilitación del siguiente corte (técnico obligatorio).
  Paralelas (no ocupan el frente): transporte, y el relleno diferido de las labores de desarrollo.
  Espera (calendario, sin equipo): curado / estabilización del relleno (seguridad), SOLO en CyR.

  T_trab,f = Σ secuenciales (h efectivas)          T_esp,f = t_curado (CyR) ó 0 (DES)
  T_ocup,f = T_trab,f + T_esp,f · H / 24           (la espera corre 24 h/día; el trabajo H h efectivas/día)

RECURSOS
  H      = guardias/día · horas efectivas/guardia (≤ 24)          N = días operativos por mes
  Cap_i  = N_i · H · DF_i · UT_i      (horas-equipo/día; N_i entero)
  Si la limpieza la hace el scoop: Cap_limpieza = Cap_carguío y la restricción de «Carguío» suma h_carg + h_limp.

FUNCIÓN OBJETIVO
  Max Z = (1/N) · Σ_f T_f · d_f                       toneladas/día
  (alternativa: Max Z = (1/N) · Σ_f m_f · T_f · d_f   margen US$/día,  m_f = ley·rec/31,1035·precio − costo)

RESTRICCIONES
  (1) Capacidad de cada etapa i:    Σ_f h_if · d_f ≤ N · Cap_i
  (2) Ocupación de cada frente f:   T_ocup,f · d_f ≤ N · H
  (3) Máximo de disparos:           d_f ≤ N · dmax_f
  (4) Integridad y no negatividad:  d_f ∈ ℤ, d_f ≥ 0

TIEMPOS EN LOS ESCENARIOS
  Seguridad (ventilación, reingreso, desatado, curado) y técnicos (habilitación): NO pueden reducirse; solo se
  permite mantenerlos o AUMENTARLOS (multiplicador ≥ 1). Los escenarios de mejora solo actúan sobre los tiempos
  improductivos reducibles (maniobras, traslados, esperas).

SOLUCIÓN Y VERIFICACIÓN
  • Relajación continua (PL, HiGHS): cota superior y PRECIOS SOMBRA. Solo válidos en la relajación continua.
  • Modelo entero (MILP, HiGHS): plan final. Se informa estado, factibilidad, cota y brecha de optimalidad.
  • Tras obtener la solución entera se COMPRUEBAN todas las restricciones (tolerancia relativa 1e-6).
  • Una solución factible no probada óptima se muestra como tal y nunca como «óptima». No se redondean
    soluciones continuas para fabricar una solución entera.
  • Cuello de botella = etapa saturada de la relajación continua con mayor precio sombra.
"""
