"""
modelo.py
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

from legacy.datos_v1_1 import ETAPAS, NOMBRE_ETAPA

EPS = 1e-9
G_POR_OZ = 31.1035


# ---------------------------------------------------------------------------
# 1. Escenarios: modificar los datos
# ---------------------------------------------------------------------------
def aplicar_ajustes(datos, aj):
    """Devuelve una copia de 'datos' con el escenario 'aj' aplicado.

    aj = {"dN": {etapa: +equipos}, "dDF": fracción sumada a la disponibilidad,
          "rend_mult": multiplicador de rendimientos,
          "t_mult": multiplicador de tiempos fijos (ventilación, maniobras)}
    """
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
        if et == "transporte":      # el rendimiento del camión sube con su velocidad
            d["parametros"]["vel_cargado_kmh"] *= rm
            d["parametros"]["vel_vacio_kmh"] *= rm
        elif et == "carguio":       # el del scoop también depende de su velocidad de acarreo
            d["parametros"]["vel_scoop_cargado_kmh"] *= rm
            d["parametros"]["vel_scoop_vacio_kmh"] *= rm
        else:
            d["equipos"][et]["rend"] *= rm
    tm = aj.get("t_mult", 1.0)
    d["parametros"]["t_ventilacion_h"] *= tm
    d["parametros"]["t_fijo_transporte_min"] *= tm
    d["parametros"]["t_fijo_scoop_min"] *= tm
    d["parametros"]["t_desatado_h"] *= tm
    return d


# ---------------------------------------------------------------------------
# 2. Coeficientes técnicos
# ---------------------------------------------------------------------------
def coeficientes(datos):
    """Calcula toneladas por disparo, horas-equipo por etapa y capacidades."""
    p, eq = datos["parametros"], datos["equipos"]
    H = p["guardias_dia"] * p["horas_efectivas_guardia"]            # h/día
    cap_h = {et: eq[et]["n"] * H * eq[et]["df"] * eq[et]["ut"] for et in ETAPAS}
    v_carg = p["vel_cargado_kmh"] * 1000 / 60                          # m/min
    v_vac = p["vel_vacio_kmh"] * 1000 / 60
    vs_carg = p["vel_scoop_cargado_kmh"] * 1000 / 60
    vs_vac = p["vel_scoop_vacio_kmh"] * 1000 / 60
    scoop_limpia = int(round(p["limpieza_con_scoop"])) == 1
    if scoop_limpia:                      # la limpieza usa las horas del mismo scoop
        cap_h["limpieza"] = cap_h["carguio"]

    frentes = []
    for f in datos["frentes"]:
        avance = f["long_taladro_m"] * f["eficiencia_avance"]
        vol = f["ancho_m"] * f["alto_m"] * avance                       # m3 rotos
        ton = vol * f["densidad_t_m3"]                                  # t por disparo
        ciclo_viaje_min = (p["t_fijo_transporte_min"]
                           + f["distancia_m"] / v_carg + f["distancia_m"] / v_vac)
        viajes = ton / (eq["transporte"]["rend"] * p["factor_llenado"])
        # ciclo del scoop según la distancia frente -> cámara de acopio
        ciclo_scoop_min = (p["t_fijo_scoop_min"] + f["dist_scoop_m"] / vs_carg
                           + f["dist_scoop_m"] / vs_vac)
        viajes_scoop = ton / max(eq["carguio"]["rend"] * p["llenado_cuchara"], EPS)
        h_carg = viajes_scoop * ciclo_scoop_min / 60
        h_limp = (h_carg * p["pct_limpieza_final"] / 100 if scoop_limpia
                  else vol / max(eq["limpieza"]["rend"], EPS))
        h = {
            "perforacion": f["n_taladros"] * f["long_taladro_m"] / max(eq["perforacion"]["rend"], EPS),
            "voladura": f["n_taladros"] / max(eq["voladura"]["rend"], EPS),
            "carguio": h_carg + (h_limp if scoop_limpia else 0.0),   # pool de horas-scoop
            "limpieza": h_limp,
            "transporte": viajes * ciclo_viaje_min / 60,
            "relleno": vol * f["ratio_relleno"] / max(eq["relleno"]["rend"], EPS),
        }
        # tiempo que el frente está ocupado (ciclo secuencial en la labor)
        t_ciclo = (h["perforacion"] + h["voladura"] + p["t_ventilacion_h"] + p["t_desatado_h"]
                   + h_carg + h_limp)
        valor_t = f["ley_au_gt"] * p["recuperacion_pct"] / 100 / G_POR_OZ * p["precio_oro_usd_oz"]
        frentes.append(dict(
            id=f["id"], nombre=f["nombre"], avance=avance, vol=vol, ton=ton,
            viajes=viajes, ciclo_viaje_min=ciclo_viaje_min, h=h, t_ciclo=t_ciclo,
            viajes_scoop=viajes_scoop, ciclo_scoop_min=ciclo_scoop_min, h_carg=h_carg, h_limp=h_limp,
            valor_t=valor_t, margen_t=valor_t - p["costo_operativo_usd_t"],
            disparos_max=f["disparos_max"]))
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
        limpieza_scoop=int(round(datos["parametros"]["limpieza_con_scoop"])) == 1,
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
    comparte = int(round(datos["parametros"]["limpieza_con_scoop"])) == 1
    for et in ETAPAS:
        if et == "limpieza" and comparte:     # la limpieza usa los scoops: ampliar "Carguío"
            out[et] = 0.0
            continue
        r = resolver(aplicar_ajustes(datos, {"dN": {et: 1}}), objetivo)
        out[et] = _valor_obj(r) - base
    return out


def recomendaciones(datos, res, adicional):
    unidad = "t/día" if res["objetivo"] == "toneladas" else "US$/día"
    eq = datos["equipos"]
    out = []
    etapas = [r for r in res["restricciones"] if r["tipo"] == "etapa"]
    por_nombre = {NOMBRE_ETAPA[et]: et for et in ETAPAS}

    if res["hay_etapa_saturada"]:
        out.append(f"CUELLO DE BOTELLA: {res['cuello']}. Es la etapa que limita la producción del ciclo "
                   f"(uso de capacidad en el 100 %).")
    else:
        out.append("Ninguna etapa está saturada: la producción está limitada por el tiempo de ciclo de "
                   "los frentes o por el máximo de disparos por frente.")

    mejor = sorted(adicional.items(), key=lambda kv: -kv[1])
    if mejor and mejor[0][1] > 1e-6:
        et, g = mejor[0]
        out.append(f"MEJOR INVERSIÓN: agregar 1 unidad de «{eq[et]['equipo']}» ({NOMBRE_ETAPA[et]}) "
                   f"aumentaría la producción en +{g:,.0f} {unidad} (re-optimizando el plan).")
        otros = [f"{NOMBRE_ETAPA[e]} (+{v:,.0f})" for e, v in mejor[1:] if v > 1e-6]
        if otros:
            out.append("Otras ampliaciones que también aportan: " + ", ".join(otros) + ".")
    else:
        out.append("Agregar un equipo adicional en una sola etapa no aumenta la producción: "
                   "hay que mejorar a la vez varios recursos o reducir tiempos de ciclo.")

    for r in sorted((r for r in etapas if r["util_lp"] >= 0.999), key=lambda r: -r["dual"]):
        et = por_nombre[r["nombre"]]
        gan_equipo = r["dual"] * res["H"] * eq[et]["df"] * eq[et]["ut"]
        out.append(f"{r['nombre']}: saturada. Precio sombra = {r['dual']:.2f} {unidad} por cada hora-equipo "
                   f"adicional (aprox. {gan_equipo:,.0f} {unidad} por equipo como máximo; la mejora real puede ser menor si aparece otra restricción).")
    if int(round(datos["parametros"]["limpieza_con_scoop"])) == 1:
        sc = next(r for r in etapas if r["nombre"] == "Carguío")
        out.append(f"Scoops: {eq['carguio']['n']} unidad(es) disponibles, uso {sc['util_int'] * 100:.0f} % "
                   f"(la limpieza final del piso comparte sus horas). El acarreo depende de la distancia "
                   f"frente-cámara de cada labor.")
    comparte = int(round(datos["parametros"]["limpieza_con_scoop"])) == 1
    ociosas = [r["nombre"] for r in etapas if r["util_int"] < 0.60 and not (comparte and r["nombre"] == "Limpieza")]
    if ociosas:
        out.append("Capacidad ociosa (< 60 % de uso): " + ", ".join(ociosas) +
                   ". No conviene ampliar estas etapas; se pueden reasignar equipos o personal.")
    ciclo = [r for r in res["restricciones"] if r["tipo"] == "frente" and r["util_lp"] >= 0.999]
    if ciclo:
        out.append("Frentes limitados por su tiempo de ciclo (" + ", ".join(r["nombre"] for r in ciclo) +
                   "): reducir ventilación/reingreso, traslape de actividades o mejorar rendimientos.")
    cota = [p["id"] for p in res["plan"] if p["en_cota"]]
    if cota:
        out.append("Frentes que llegan al máximo de disparos permitido: " + ", ".join(cota) +
                   ". Habilitar más accesos o ventilación permitiría más disparos.")
    dif = res["obj_lp"] - res["obj_int"]
    if dif > 5 and res["objetivo"] == "toneladas":
        out.append(f"Los disparos son enteros: se pierden {dif:,.0f} t/día respecto a la solución "
                   f"continua ({res['ton_lp']:,.0f} t/día).")
    return out


def analizar(datos, objetivo="toneladas"):
    res = resolver(datos, objetivo)
    res["adicional"] = equipo_adicional(datos, objetivo, res)
    res["recomendaciones"] = recomendaciones(datos, res, res["adicional"])
    return res


# ---------------------------------------------------------------------------
# 5. Escenarios
# ---------------------------------------------------------------------------
ESCENARIOS_BASE = [
    dict(nombre="Base", dN={}, dDF=0.0, rend_mult=1.0, t_mult=1.0),
    dict(nombre="+1 jumbo", dN={"perforacion": 1}, dDF=0.0, rend_mult=1.0, t_mult=1.0),
    dict(nombre="+1 scoop (LHD)", dN={"carguio": 1}, dDF=0.0, rend_mult=1.0, t_mult=1.0),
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


# ---------------------------------------------------------------------------
# 6. Texto del modelo matemático
# ---------------------------------------------------------------------------
TEXTO_MODELO = """\
FORMULACIÓN DEL MODELO MATEMÁTICO
=================================

CONJUNTOS
  f = 1, ..., F        frentes de trabajo (tajos, galerías, cruceros)
  i ∈ {perforación, voladura, carguío, limpieza, transporte, relleno}

VARIABLES DE DECISIÓN
  d_f  = número de disparos (rounds) por MES en el frente f      (d_f ≥ 0, entera)
       (se planifica sobre N días operativos al mes para que los disparos enteros no distorsionen el plan)

PARÁMETROS DEL FRENTE f
  V_f  = ancho · alto · (L · η)                 volumen roto por disparo (m³)
  T_f  = V_f · ρ                                toneladas rotas por disparo (t)
  m_f  = ley·rec/31,1035 · precio − costo       margen por tonelada (US$/t)
  h_if = horas-equipo de la etapa i por disparo en el frente f:
         perforación : N_taladros · L / rend_perf
         voladura    : N_taladros / rend_vol
         carguío     : (T_f / (cuchara · llenado)) · ciclo_scoop_f / 60
                       ciclo_scoop_f = t_fijo + dscoop_f / v_cargado + dscoop_f / v_vacío
         limpieza    : si la hace el scoop:  h_carg,f · %limpieza_final   (comparte las horas del scoop)
                       si la hace una cuadrilla: V_f / rend_limp
         transporte  : (T_f / (cap_camión · llenado)) · ciclo_viaje_f / 60
                       ciclo_viaje_f = t_fijo + dist_f / v_cargado + dist_f / v_vacío
         relleno     : V_f · ratio_relleno_f / rend_rell
  C_f  = h_perf,f + h_vol,f + t_ventilación + t_desatado + h_carg,f + h_limp,f   tiempo de ciclo en el frente (h)

PARÁMETROS DE LOS RECURSOS
  H        = guardias/día · horas efectivas/guardia                    (h/día)
  Cap_i    = N_i · H · DF_i · UT_i                                     (horas-equipo/día)
  N        = días operativos por mes (horizonte de planeamiento)
  Scoops   : si la limpieza la hace el scoop, la restricción de «Carguío» suma las horas de carguío y
             de limpieza (h_carg + h_limp) contra la capacidad de los N scoops.

FUNCIÓN OBJETIVO
  Max Z = (1/N) · Σ_f T_f · d_f                       (toneladas de mineral por día)
  (alternativa: Max Z = (1/N) · Σ_f m_f · T_f · d_f   margen en US$/día)

RESTRICCIONES
  (1) Capacidad de cada etapa:      Σ_f h_if · d_f  ≤  N · Cap_i          para cada etapa i
  (2) Tiempo de ciclo por frente:   C_f · d_f  ≤  N · H                   para cada frente f
  (3) Máximo de disparos:           d_f ≤ N · dmax_f                      para cada frente f
  (4) No negatividad y enteros:     d_f ≥ 0, d_f ∈ ℤ

SOLUCIÓN
  • La relajación continua (PL) se resuelve con HiGHS (scipy.optimize.linprog) y entrega los
    PRECIOS SOMBRA de cada restricción: cuánto aumenta Z por cada hora-equipo adicional.
  • El plan final se obtiene con PL entera (scipy.optimize.milp), porque los disparos son enteros.
  • CUELLO DE BOTELLA = etapa cuya restricción (1) está saturada y tiene el mayor precio sombra.
  • Para cada etapa se re-optimiza agregando 1 equipo, para medir la mejora real.
"""
