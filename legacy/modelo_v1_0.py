"""
[CONGELADO - V1.0] modelo.py
=========
Modelo de Programación Lineal (PL) y Programación Lineal Entera para optimizar
el ciclo de operaciones mineras:

    PERFORACIÓN -> VOLADURA -> CARGUÍO -> LIMPIEZA -> TRANSPORTE -> RELLENO

Variable de decisión:  d_f = disparos (rounds) por día en el frente f.
Función objetivo    :  maximizar toneladas/día (o margen US$/día).
Restricciones       :  capacidad de cada etapa, tiempo de ciclo de cada frente
                       y máximo de disparos por frente.
"""
from copy import deepcopy

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from legacy.datos_v1_0 import ETAPAS, NOMBRE_ETAPA

EPS = 1e-9
G_POR_OZ = 31.1035


# ---------------------------------------------------------------------------
# 1. Escenarios: modificar los datos
# ---------------------------------------------------------------------------
def aplicar_ajustes(datos, aj):
    d = deepcopy(datos)
    if not aj:
        return d
    for et, inc in aj.get("dN", {}).items():
        d["equipos"][et]["n"] = max(0, int(round(d["equipos"][et]["n"] + inc)))
    ddf = aj.get("dDF", 0.0)
    for et in ETAPAS:
        d["equipos"][et]["df"] = min(1.0, max(0.01, d["equipos"][et]["df"] + ddf))
    rm = aj.get("rend_mult", 1.0)
    for et in ETAPAS:
        if et == "transporte":
            d["parametros"]["vel_cargado_kmh"] *= rm
            d["parametros"]["vel_vacio_kmh"] *= rm
        else:
            d["equipos"][et]["rend"] *= rm
    tm = aj.get("t_mult", 1.0)
    d["parametros"]["t_ventilacion_h"] *= tm
    d["parametros"]["t_fijo_transporte_min"] *= tm
    return d


# ---------------------------------------------------------------------------
# 2. Coeficientes técnicos
# ---------------------------------------------------------------------------
def coeficientes(datos):
    p, eq = datos["parametros"], datos["equipos"]
    H = p["guardias_dia"] * p["horas_efectivas_guardia"]
    cap_h = {et: eq[et]["n"] * H * eq[et]["df"] * eq[et]["ut"] for et in ETAPAS}
    v_carg = p["vel_cargado_kmh"] * 1000 / 60
    v_vac = p["vel_vacio_kmh"] * 1000 / 60
    frentes = []
    for f in datos["frentes"]:
        avance = f["long_taladro_m"] * f["eficiencia_avance"]
        vol = f["ancho_m"] * f["alto_m"] * avance
        ton = vol * f["densidad_t_m3"]
        ciclo_viaje_min = (p["t_fijo_transporte_min"] + f["distancia_m"] / v_carg + f["distancia_m"] / v_vac)
        viajes = ton / (eq["transporte"]["rend"] * p["factor_llenado"])
        h = {
            "perforacion": f["n_taladros"] * f["long_taladro_m"] / max(eq["perforacion"]["rend"], EPS),
            "voladura": f["n_taladros"] / max(eq["voladura"]["rend"], EPS),
            "carguio": ton / max(eq["carguio"]["rend"], EPS),
            "limpieza": vol / max(eq["limpieza"]["rend"], EPS),
            "transporte": viajes * ciclo_viaje_min / 60,
            "relleno": vol * f["ratio_relleno"] / max(eq["relleno"]["rend"], EPS),
        }
        t_ciclo = (h["perforacion"] + h["voladura"] + p["t_ventilacion_h"] + h["carguio"] + h["limpieza"])
        valor_t = f["ley_au_gt"] * p["recuperacion_pct"] / 100 / G_POR_OZ * p["precio_oro_usd_oz"]
        frentes.append(dict(id=f["id"], nombre=f["nombre"], avance=avance, vol=vol, ton=ton, viajes=viajes,
                            ciclo_viaje_min=ciclo_viaje_min, h=h, t_ciclo=t_ciclo, valor_t=valor_t,
                            margen_t=valor_t - p["costo_operativo_usd_t"], disparos_max=f["disparos_max"]))
    return dict(H=H, cap_h=cap_h, frentes=frentes)


# ---------------------------------------------------------------------------
# 3. Resolver el modelo
# ---------------------------------------------------------------------------
def resolver(datos, objetivo="toneladas"):
    """Resuelve el modelo (PL para precios sombra y PL entera para el plan)."""
    co = coeficientes(datos)
    fr = co["frentes"]
    F = len(fr)
    dias = max(1.0, float(datos["parametros"].get("dias_mes", 26)))
    if F == 0:
        raise ValueError("Debe haber al menos un frente de trabajo.")

    # d_f = disparos por MES (enteros); la función objetivo se expresa por DÍA
    if objetivo == "toneladas":
        c = np.array([f["ton"] / dias for f in fr])
    else:
        c = np.array([f["margen_t"] * f["ton"] / dias for f in fr])

    A, b, nombres, tipos = [], [], [], []
    for et in ETAPAS:
        A.append([f["h"][et] for f in fr]); b.append(co["cap_h"][et] * dias)
        nombres.append(NOMBRE_ETAPA[et]); tipos.append("etapa")
    for k, f in enumerate(fr):
        fila = [0.0] * F
        fila[k] = f["t_ciclo"]
        A.append(fila); b.append(co["H"] * dias)
        nombres.append("Ciclo " + f["id"]); tipos.append("frente")
    A, b = np.array(A, float), np.array(b, float)
    ub = np.array([f["disparos_max"] * dias for f in fr], float)

    lp = linprog(-c, A_ub=A, b_ub=b, bounds=list(zip(np.zeros(F), ub)), method="highs")
    if not lp.success:
        raise RuntimeError("El solver no encontró solución: " + str(lp.message))
    x_lp = lp.x
    duales = -lp.ineqlin.marginals
    duales_cota = -lp.upper.marginals

    mi = milp(-c, constraints=LinearConstraint(A, -np.inf, b), integrality=np.ones(F),
              bounds=Bounds(np.zeros(F), ub))
    x_int = np.round(mi.x) if mi.success and mi.x is not None else np.floor(x_lp + 1e-9)

    uso_lp, uso_int = A @ x_lp, A @ x_int
    restricciones = []
    for i, nom in enumerate(nombres):
        restricciones.append(dict(
            nombre=nom, tipo=tipos[i], capacidad=b[i], uso_lp=uso_lp[i], uso_int=uso_int[i],
            util_lp=uso_lp[i] / b[i] if b[i] > EPS else (1.0 if uso_lp[i] > EPS else 0.0),
            util_int=uso_int[i] / b[i] if b[i] > EPS else (1.0 if uso_int[i] > EPS else 0.0),
            holgura_lp=(b[i] - uso_lp[i]) / dias,
            dual=max(0.0, duales[i]) * dias))      # por hora-equipo adicional POR DÍA
        restricciones[-1]["capacidad"] = b[i] / dias
        restricciones[-1]["uso_lp"] = uso_lp[i] / dias
        restricciones[-1]["uso_int"] = uso_int[i] / dias

    plan = []
    for k, f in enumerate(fr):
        plan.append(dict(
            id=f["id"], nombre=f["nombre"], ton_disparo=f["ton"],
            d_lp=x_lp[k] / dias, d_int=int(x_int[k]) / dias, d_mes=int(x_int[k]),
            ton_int=f["ton"] * x_int[k] / dias, ton_lp=f["ton"] * x_lp[k] / dias,
            margen_int=f["margen_t"] * f["ton"] * x_int[k] / dias,
            en_cota=bool(duales_cota[k] > EPS),
            t_ciclo=f["t_ciclo"], margen_t=f["margen_t"]))

    etapas_r = [r for r in restricciones if r["tipo"] == "etapa"]
    saturadas = [r for r in etapas_r if r["util_lp"] >= 0.999]
    if saturadas:
        cuello = max(saturadas, key=lambda r: r["dual"])["nombre"]
    else:
        cuello = max(etapas_r, key=lambda r: r["util_lp"])["nombre"]

    return dict(
        objetivo=objetivo, H=co["H"], coef=co, plan=plan, restricciones=restricciones,
        ton_int=float(sum(p_["ton_int"] for p_ in plan)),
        ton_lp=float(sum(p_["ton_lp"] for p_ in plan)),
        margen_int=float(sum(p_["margen_int"] for p_ in plan)),
        disparos_int=float(sum(p_["d_int"] for p_ in plan)), disparos_mes=int(sum(p_["d_mes"] for p_ in plan)),
        dias=dias,
        cuello=cuello, hay_etapa_saturada=bool(saturadas),
        obj_lp=float(-lp.fun), obj_int=float(c @ x_int))


# ---------------------------------------------------------------------------
# 4. Análisis: equipo adicional por etapa + recomendaciones
# ---------------------------------------------------------------------------
def _valor_obj(res):
    return res["ton_int"] if res["objetivo"] == "toneladas" else res["margen_int"]


def equipo_adicional(datos, objetivo, res_base):
    """Ganancia real (re-optimizando) de agregar 1 equipo en cada etapa."""
    base = _valor_obj(res_base)
    out = {}
    for et in ETAPAS:
        r = resolver(aplicar_ajustes(datos, {"dN": {et: 1}}), objetivo)
        out[et] = _valor_obj(r) - base
    return out


def analizar(datos, objetivo="toneladas"):
    res = resolver(datos, objetivo)
    res["adicional"] = equipo_adicional(datos, objetivo, res)
    return res


# ---------------------------------------------------------------------------
# 5. Escenarios
# ---------------------------------------------------------------------------
ESCENARIOS_BASE = [
    dict(nombre="Base", dN={}, dDF=0.0, rend_mult=1.0, t_mult=1.0),
    dict(nombre="+1 jumbo", dN={"perforacion": 1}, dDF=0.0, rend_mult=1.0, t_mult=1.0),
    dict(nombre="+1 jumbo +1 LHD", dN={"perforacion": 1, "carguio": 1}, dDF=0.0, rend_mult=1.0, t_mult=1.0),
    dict(nombre="Disponibilidad +5 pts", dN={}, dDF=0.05, rend_mult=1.0, t_mult=1.0),
    dict(nombre="Rendimientos +10 %", dN={}, dDF=0.0, rend_mult=1.10, t_mult=1.0),
    dict(nombre="Tiempos fijos -20 %", dN={}, dDF=0.0, rend_mult=1.0, t_mult=0.80),
    dict(nombre="Optimista", dN={"perforacion": 1, "carguio": 1}, dDF=0.05, rend_mult=1.10, t_mult=0.90),
    dict(nombre="Pesimista", dN={}, dDF=-0.05, rend_mult=0.90, t_mult=1.20),
]


def ejecutar_escenarios(datos, escenarios, objetivo="toneladas"):
    filas, base = [], None
    for esc in escenarios:
        r = resolver(aplicar_ajustes(datos, esc), objetivo)
        v = _valor_obj(r)
        if base is None:
            base = v
        filas.append(dict(
            nombre=esc["nombre"], ton_int=r["ton_int"], ton_lp=r["ton_lp"],
            margen_int=r["margen_int"], disparos=r["disparos_int"], cuello=r["cuello"],
            delta_pct=(v / base - 1) * 100 if base and base > 0 else 0.0))
    return filas


