"""
excel_io.py   (V1.2)
====================
Lectura y escritura de la base de datos y de los resultados en Excel.

  • Lectura POR NOMBRE DE ENCABEZADO (no por posición de columna).
  • Versión del esquema: hoja «Meta» (esquema_version). Sin hoja Meta se detecta V1.0 / V1.1 por sus encabezados.
  • Migración EXPLÍCITA V1.0 -> V1.2 y V1.1 -> V1.2 con lista de avisos; los formatos no reconocidos se rechazan.
  • Todo dato importado pasa por modelo.validar_datos() antes de usarse.
"""
import unicodedata
from copy import deepcopy

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from legacy import modelo_v1_2 as modelo
from legacy.datos_v1_2 import (CAT_IMPRODUCTIVO, CAT_SEGURIDAD, CAT_TECNICO, COLUMNAS_FRENTE, DEFINICION_ETAPAS,
                        DESCRIPCION_MINA, EQUIPOS, ESQUEMA_VERSION, ETAPAS, NOMBRE_ETAPA, PARAM_CLAVES,
                        PARAM_DEFECTO, PARAM_META, TIPO_CYR, TIPO_DESARROLLO, UNIDAD_CUCHARA)

AZUL = PatternFill("solid", fgColor="1F3864")
GRIS = PatternFill("solid", fgColor="F2F2F2")
ROJO = PatternFill("solid", fgColor="F9D9D5")
BORDE = Border(*(Side(style="thin", color="BFBFBF"),) * 4)

VERSIONES_SOPORTADAS = ("1.0", "1.1", "1.2")

# clave interna -> encabezado de la hoja Frentes (idéntico en V1.0, V1.1 y V1.2)
ENCABEZADOS_FRENTE = {
    "id": "ID", "nombre": "Frente", "tipo_labor": "Tipo de labor", "ancho_m": "Ancho (m)", "alto_m": "Alto (m)",
    "long_taladro_m": "Long. taladro (m)", "n_taladros": "N° taladros", "eficiencia_avance": "Eficiencia de avance",
    "densidad_t_m3": "Densidad (t/m3)", "ley_au_gt": "Ley Au (g/t)", "distancia_m": "Distancia a ore pass (m)",
    "dist_scoop_m": "Acarreo scoop frente-cámara (m)", "ratio_relleno": "Ratio de relleno",
    "disparos_max": "Máx. disparos/día",
}
TEXTO = {"id", "nombre", "tipo_labor"}
ENCABEZADOS_EQUIPO = ["Etapa", "Equipo / recurso", "N° unidades", "Disponibilidad física (DF)", "Utilización (UT)",
                      "Rendimiento", "Unidad rendimiento"]


class ErrorImportacion(ValueError):
    """El archivo Excel no se pudo importar (formato incompatible, datos ausentes o inválidos)."""


def _norm(s):
    """Normaliza un encabezado: sin tildes, minúsculas, espacios simples."""
    t = unicodedata.normalize("NFKD", str(s if s is not None else "")).encode("ascii", "ignore").decode()
    return " ".join(t.casefold().split())


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------
def _tabla(ws, fila0, encabezados, filas, resaltar=()):
    for j, h in enumerate(encabezados, 1):
        c = ws.cell(fila0, j, h)
        c.font, c.fill, c.border = Font(bold=True, color="FFFFFF"), AZUL, BORDE
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, fila in enumerate(filas, fila0 + 1):
        for j, v in enumerate(fila, 1):
            c = ws.cell(i, j, v)
            c.border = BORDE
            if (i - fila0 - 1) in resaltar:
                c.fill = ROJO
            elif (i - fila0) % 2 == 0:
                c.fill = GRIS
    return fila0 + len(filas) + 2


def _ajustar(ws, minimo=10, maximo=60):
    for col in ws.columns:
        ancho = max((len(str(c.value)) for c in col if c.value is not None), default=0)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(ancho + 2, minimo), maximo)


def _f(v):
    """Convierte tipos numpy a tipos nativos para openpyxl."""
    if hasattr(v, "item"):
        return v.item()
    return v


def _hojas_datos(wb, datos, con_calculos=True):
    ws = wb.create_sheet("Meta")
    ws["A1"], ws["B1"] = "esquema_version", ESQUEMA_VERSION
    ws["A2"], ws["B2"] = "aplicacion", "Optimizador del Ciclo de Operaciones Mineras V1.2"
    ws["A3"], ws["B3"] = "alcance", modelo.ALCANCE_MODELO
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 20, 120

    ws = wb.create_sheet("Parametros")
    _tabla(ws, 1, ["Clave", "Categoría", "Descripción", "Unidad", "Valor"],
           [[c, cat, d, u, _f(datos["parametros"][c])] for c, cat, d, u, _v in PARAM_META])
    _ajustar(ws, 12, 70)

    ws = wb.create_sheet("Frentes")
    _tabla(ws, 1, [ENCABEZADOS_FRENTE[k] for k in COLUMNAS_FRENTE],
           [[_f(f[k]) for k in COLUMNAS_FRENTE] for f in datos["frentes"]])
    _ajustar(ws, 12, 34)
    ws.row_dimensions[1].height = 32

    ws = wb.create_sheet("Equipos")
    eq = datos["equipos"]
    _tabla(ws, 1, ENCABEZADOS_EQUIPO,
           [[NOMBRE_ETAPA[e], eq[e]["equipo"], _f(eq[e]["n"]), _f(eq[e]["df"]), _f(eq[e]["ut"]),
             _f(eq[e]["rend"]), eq[e]["unidad"]] for e in ETAPAS])
    _ajustar(ws, 12, 52)
    ws.row_dimensions[1].height = 32

    if con_calculos:
        co = modelo.coeficientes(datos)
        ws = wb.create_sheet("Calculos")
        enc = ["ID", "Frente", "Tipo de labor", "Volumen roto (m3/disparo)", "Toneladas (t/disparo)",
               "Carguío principal (t)", "Remanente a limpieza (t)"] + \
              [f"Horas {NOMBRE_ETAPA[e]} (h/disparo)" for e in ETAPAS] + \
              ["Trabajo secuencial en frente (h)", "Espera de curado (h)", "Ocupación equivalente (h)",
               "Valor (US$/t)", "Margen (US$/t)"]
        filas = [[f["id"], f["nombre"], f["tipo_labor"], round(f["vol"], 2), round(f["ton"], 1),
                  round(f["ton_carg"], 1), round(f["ton_limp"], 1)] +
                 [round(f["h"][e], 3) for e in ETAPAS] +
                 [round(f["t_trab"], 3), round(f["t_espera"], 3), round(f["t_ocup"], 3),
                  round(f["valor_t"], 1), round(f["margen_t"], 1)] for f in co["frentes"]]
        fin = _tabla(ws, 1, enc, filas)
        ws.cell(fin, 1, "Capacidad diaria por etapa (horas-equipo/día = N · H · DF · UT)").font = Font(bold=True)
        _tabla(ws, fin + 1, ["Etapa", "Capacidad (h/día)"],
               [[NOMBRE_ETAPA[e], round(co["cap_h"][e], 2)] for e in ETAPAS])
        _ajustar(ws, 12, 30)
        ws.row_dimensions[1].height = 48


def guardar_datos(path, datos):
    """Crea el Excel de la base de datos (esquema V1.2)."""
    modelo.exigir_datos_validos(datos)
    wb = Workbook()
    ws = wb.active
    ws.title = "Leeme"
    for i, linea in enumerate(DESCRIPCION_MINA, 1):
        ws.cell(i, 1, linea).font = Font(bold=(i == 1), size=14 if i == 1 else 11)
    r = len(DESCRIPCION_MINA) + 2
    ws.cell(r, 1, "Definición de las etapas del ciclo").font = Font(bold=True)
    for k, e in enumerate(ETAPAS, 1):
        ws.cell(r + k, 1, f"{NOMBRE_ETAPA[e]}: {DEFINICION_ETAPAS[e]}")
    r += len(ETAPAS) + 2
    ws.cell(r, 1, "Clasificación de los tiempos").font = Font(bold=True)
    for k, cat in enumerate([CAT_SEGURIDAD, CAT_TECNICO, CAT_IMPRODUCTIVO], 1):
        ws.cell(r + k, 1, f"{cat}: " + ", ".join(c for c, ct, *_ in PARAM_META if ct == cat))
    ws.column_dimensions["A"].width = 150
    _hojas_datos(wb, datos)
    wb.save(path)


# ---------------------------------------------------------------------------
# Lectura por encabezados
# ---------------------------------------------------------------------------
def _leer_tabla(ws):
    """Devuelve (encabezados_normalizados, filas) donde cada fila es {encabezado_norm: valor}."""
    filas_xl = list(ws.iter_rows(values_only=True))
    if not filas_xl:
        return [], []
    enc = [_norm(h) for h in filas_xl[0]]
    filas = []
    for k, fila in enumerate(filas_xl[1:], 2):
        if all(v is None or str(v).strip() == "" for v in fila):
            continue
        d = {h: v for h, v in zip(enc, fila) if h}
        d["_fila"] = k
        filas.append(d)
    return enc, filas


def _numero(v, donde):
    if isinstance(v, bool) or v is None or (isinstance(v, str) and not v.strip()):
        raise ErrorImportacion(f"{donde}: la celda está vacía o no es un número.")
    try:
        return float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise ErrorImportacion(f"{donde}: '{v}' no es un número.")


def detectar_version(wb, enc_frentes):
    """Versión del esquema: hoja Meta o, si no existe, inferida por encabezados."""
    if "Meta" in wb.sheetnames:
        for fila in wb["Meta"].iter_rows(values_only=True):
            if fila and _norm(fila[0]) == "esquema_version":
                v = str(fila[1]).strip() if len(fila) > 1 and fila[1] is not None else ""
                if v not in VERSIONES_SOPORTADAS:
                    raise ErrorImportacion(
                        f"Esquema de datos '{v}' no soportado. Esta aplicación lee las versiones "
                        f"{', '.join(VERSIONES_SOPORTADAS)}. Exporte la base de datos desde una versión compatible.")
                return v
        raise ErrorImportacion("La hoja 'Meta' no contiene 'esquema_version'.")
    return "1.1" if _norm(ENCABEZADOS_FRENTE["dist_scoop_m"]) in enc_frentes else "1.0"


def _leer_crudo(wb):
    """Lee las tres hojas por nombre de encabezado (sin interpretar la versión)."""
    for h in ("Parametros", "Frentes", "Equipos"):
        if h not in wb.sheetnames:
            raise ErrorImportacion(f"Falta la hoja '{h}' en el archivo Excel. Hojas encontradas: {', '.join(wb.sheetnames)}.")
    enc_p, filas_p = _leer_tabla(wb["Parametros"])
    enc_f, filas_f = _leer_tabla(wb["Frentes"])
    enc_e, filas_e = _leer_tabla(wb["Equipos"])
    return (enc_p, filas_p), (enc_f, filas_f), (enc_e, filas_e)


def importar_excel(path):
    """Importa una base de datos Excel de cualquier versión soportada.

    Devuelve (datos_V1_2, avisos, version_origen). Lanza ErrorImportacion o modelo.ErrorDeValidacion.
    """
    try:
        wb = load_workbook(path, data_only=True)
    except Exception as e:  # noqa
        raise ErrorImportacion(f"No se pudo abrir el archivo Excel: {e}")
    (enc_p, fil_p), (enc_f, fil_f), (enc_e, fil_e) = _leer_crudo(wb)
    version = detectar_version(wb, enc_f)

    # --- parámetros (por 'Clave' y 'Valor')
    for h in ("clave", "valor"):
        if h not in enc_p:
            raise ErrorImportacion(f"Hoja 'Parametros': falta la columna '{h.capitalize()}'. Encabezados: {enc_p}.")
    parametros = {}
    for f in fil_p:
        clave = str(f["clave"]).strip() if f.get("clave") is not None else ""
        if clave:
            parametros[clave] = _numero(f["valor"], f"Hoja 'Parametros', fila {f['_fila']} ({clave})")

    # --- frentes (por encabezado)
    requeridas = [k for k in COLUMNAS_FRENTE if not (k == "dist_scoop_m" and version != "1.2")]
    faltan = [ENCABEZADOS_FRENTE[k] for k in requeridas if _norm(ENCABEZADOS_FRENTE[k]) not in enc_f]
    if faltan:
        raise ErrorImportacion(f"Hoja 'Frentes' (esquema {version}): faltan las columnas: {', '.join(faltan)}.")
    frentes = []
    for fila in fil_f:
        f = {}
        for k in COLUMNAS_FRENTE:
            h = _norm(ENCABEZADOS_FRENTE[k])
            if h not in fila:
                continue
            v = fila[h]
            f[k] = (str(v).strip() if v is not None else "") if k in TEXTO else \
                _numero(v, f"Hoja 'Frentes', fila {fila['_fila']} ({ENCABEZADOS_FRENTE[k]})")
        frentes.append(f)

    # --- equipos (por encabezado)
    req_e = [_norm(h) for h in ENCABEZADOS_EQUIPO]
    faltan = [h for h, n in zip(ENCABEZADOS_EQUIPO, req_e) if n not in enc_e]
    if faltan:
        raise ErrorImportacion(f"Hoja 'Equipos': faltan las columnas: {', '.join(faltan)}.")
    por_nombre = {_norm(NOMBRE_ETAPA[e]): e for e in ETAPAS}
    equipos = {}
    for fila in fil_e:
        et = por_nombre.get(_norm(fila[req_e[0]]))
        if et is None:
            continue
        equipos[et] = dict(
            equipo=str(fila[req_e[1]]).strip(), unidad=str(fila[req_e[6]]).strip(),
            n=_numero(fila[req_e[2]], f"Hoja 'Equipos', fila {fila['_fila']} (N° unidades)"),
            df=_numero(fila[req_e[3]], f"Hoja 'Equipos', fila {fila['_fila']} (DF)"),
            ut=_numero(fila[req_e[4]], f"Hoja 'Equipos', fila {fila['_fila']} (UT)"),
            rend=_numero(fila[req_e[5]], f"Hoja 'Equipos', fila {fila['_fila']} (Rendimiento)"))
    faltan = [NOMBRE_ETAPA[e] for e in ETAPAS if e not in equipos]
    if faltan:
        raise ErrorImportacion("Hoja 'Equipos': faltan las etapas: " + ", ".join(faltan) + ".")

    datos, avisos = migrar({"parametros": parametros, "frentes": frentes, "equipos": equipos}, version)
    modelo.exigir_datos_validos(datos)
    return datos, avisos, version


def leer_datos(path):
    """Compatibilidad: devuelve solo la base de datos (V1.2)."""
    return importar_excel(path)[0]


# ---------------------------------------------------------------------------
# Migración explícita
# ---------------------------------------------------------------------------
def _tipo_labor(texto, fid):
    t = _norm(texto)
    if t == _norm(TIPO_CYR):
        return TIPO_CYR
    if t == _norm(TIPO_DESARROLLO):
        return TIPO_DESARROLLO
    raise ErrorImportacion(f"Frente '{fid}': el tipo de labor '{texto}' no se reconoce. "
                           f"Use '{TIPO_CYR}' o '{TIPO_DESARROLLO}'.")


def migrar(crudo, version):
    """Lleva una base de datos V1.0 / V1.1 al esquema V1.2. Devuelve (datos, avisos)."""
    if version not in VERSIONES_SOPORTADAS:
        raise ErrorImportacion(f"Esquema '{version}' no soportado.")
    datos = deepcopy(crudo)
    p, frentes, eq = datos["parametros"], datos["frentes"], datos["equipos"]
    avisos = []
    if version == "1.2":
        return datos, avisos
    avisos.append(f"Base de datos con esquema V{version} migrada al esquema V{ESQUEMA_VERSION}.")

    # --- parámetros nuevos
    nuevos = [c for c in PARAM_CLAVES if c not in p]
    if "dias_mes" in nuevos:
        avisos.append("Falta 'dias_mes': se asignó el valor por defecto 26 días operativos/mes.")
    if version == "1.0":
        p["limpieza_con_scoop"] = PARAM_DEFECTO["limpieza_con_scoop"]
        nuevos = [c for c in nuevos if c != "limpieza_con_scoop"]
        avisos.append("LIMPIEZA: en V1.0 la limpieza se modelaba con una cuadrilla sobre el 100 % del volumen "
                      f"({eq.get('limpieza', {}).get('rend', '?')} m3/h). En V1.2 la limpieza solo recoge el material "
                      "remanente (pct_limpieza_final) y por defecto la hace el scoop (limpieza_con_scoop = 1). "
                      f"Se asignó un rendimiento de cuadrilla de {EQUIPOS['limpieza']['rend']} m3/h; revíselo si activa la cuadrilla.")
        if "limpieza" in eq:
            eq["limpieza"]["rend"] = EQUIPOS["limpieza"]["rend"]
            eq["limpieza"]["unidad"] = EQUIPOS["limpieza"]["unidad"]
    if version == "1.1":
        avisos.append(f"pct_limpieza_final = {p.get('pct_limpieza_final', '?')} %: en V1.1 era un esfuerzo ADICIONAL de horas "
                      "sobre el carguío del 100 % del tonelaje; en V1.2 es el MATERIAL REMANENTE (% del tonelaje que "
                      "queda en el piso), con balance de masas. Revise el valor.")
    for c in nuevos:
        p[c] = PARAM_DEFECTO[c]
    if nuevos:
        avisos.append("Parámetros nuevos incorporados con valores por defecto: " + ", ".join(nuevos) +
                      ". Los tiempos de seguridad y técnicos (ventilación, desatado, curado del relleno, habilitación) "
                      "no son reducibles.")

    # --- equipos: el carguío pasa de productividad (t/h) a capacidad de cuchara (t)
    c = eq.get("carguio")
    if c is not None:
        u = _norm(c.get("unidad"))
        if u == _norm("t/h"):
            avisos.append(f"CARGUÍO: el rendimiento de {c['rend']:g} t/h de V{version} es una PRODUCTIVIDAD y NO una "
                          f"capacidad de cuchara; no se reutiliza como tal. Se asignó la capacidad de cuchara por defecto "
                          f"de {EQUIPOS['carguio']['rend']:g} t ({UNIDAD_CUCHARA}). Revise el valor del scoop.")
            c["rend"], c["unidad"] = EQUIPOS["carguio"]["rend"], UNIDAD_CUCHARA
        elif u != _norm(UNIDAD_CUCHARA):
            raise ErrorImportacion(f"Hoja 'Equipos', carguío: unidad de rendimiento '{c.get('unidad')}' no reconocida. "
                                   f"Se esperaba 't/h' (V1.0) o '{UNIDAD_CUCHARA}'.")

    # --- frentes: tipo de labor explícito y distancia de acarreo del scoop
    sin_scoop = []
    for f in frentes:
        f["tipo_labor"] = _tipo_labor(f.get("tipo_labor", ""), f.get("id", "?"))
        if "dist_scoop_m" not in f:
            f["dist_scoop_m"] = 150.0
            sin_scoop.append(f.get("id", "?"))
    if sin_scoop:
        avisos.append("Distancia de acarreo del scoop no existía en V1.0: se asignó 150 m a los frentes "
                      + ", ".join(sin_scoop) + ". Revise estos valores.")
    return datos, avisos


# ---------------------------------------------------------------------------
# Exportación de resultados (solo resultados vigentes)
# ---------------------------------------------------------------------------
def exportar_resultados(path, datos, res, esc_res=None):
    """Exporta datos + resultados (+ escenarios) a un libro de Excel.

    Rechaza resultados que no correspondan a los datos y a la función objetivo actuales.
    """
    modelo.exigir_datos_validos(datos)
    if res.get("huella") != modelo.huella_datos(datos, res["objetivo"]):
        raise modelo.ResultadoObsoleto("Los resultados están desactualizados: los datos de entrada o la función "
                                       "objetivo cambiaron después de resolver. Vuelva a resolver el modelo.")
    if esc_res:
        actual = modelo.huella_datos(datos, res["objetivo"])
        if any(e.get("huella_base") != actual for e in esc_res):
            raise modelo.ResultadoObsoleto("Los escenarios están desactualizados (datos o función objetivo distintos). "
                                           "Vuelva a ejecutar los escenarios.")
    unidad = "t/día" if res["objetivo"] == "toneladas" else "US$/día"
    sv, sc = res["solver"], res["scoops"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws["A1"] = "RESULTADOS DE LA OPTIMIZACIÓN DEL CICLO MINERO - MINA CERRO ALTO (ficticia) - V1.2"
    ws["A1"].font = Font(bold=True, size=14)
    obj = "Maximizar toneladas/día" if res["objetivo"] == "toneladas" else "Maximizar margen US$/día"
    resumen = [
        ("Función objetivo", obj),
        ("Estado del solucionador", sv["estado"]),
        ("Producción del plan entero", f"{res['ton_int']:,.1f} t/día"),
        ("Cota superior de la relajación continua", f"{res['ton_lp']:,.1f} t/día"),
        ("Margen del plan (US$/día)", f"{res['margen_int']:,.0f}"),
        ("Disparos por mes (total)", res["disparos_mes"]),
        ("Cuello de botella (relajación continua)", res["cuello"]),
        ("Restricciones activas - relajación continua", ", ".join(res["activas_lp"]) or "ninguna"),
        ("Restricciones activas - modelo entero", ", ".join(res["activas_int"]) or "ninguna"),
        ("Horas efectivas por frente y día", res["H"]),
        ("Alcance", res["alcance"]),
    ]
    for i, (a, b) in enumerate(resumen, 3):
        ws.cell(i, 1, a).font = Font(bold=True)
        c = ws.cell(i, 2, b)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 110

    ws = wb.create_sheet("Solver")
    _tabla(ws, 1, ["Concepto", "Valor"], [
        ["Estado (modelo entero)", sv["estado"]], ["Mensaje de HiGHS", sv["mensaje"]],
        ["Solución óptima probada", "Sí" if sv["optima"] else "NO"], ["Solución factible", "Sí" if sv["factible"] else "NO"],
        ["Restricciones verificadas tras la solución", "Sí" if sv["verificada"] else "NO"],
        ["Violación máxima (relativa)", float(sv["max_violacion"])],
        [f"Valor del plan ({unidad})", float(sv["valor"])], [f"Cota de la relajación continua ({unidad})", float(sv["cota_relajacion"])],
        [f"Cota dual del MILP ({unidad})", float(sv["cota_milp"])], [f"Cota usada ({unidad})", float(sv["cota"])],
        ["Brecha absoluta", float(sv["brecha_abs"])], ["Brecha relativa", float(sv["brecha_rel"])],
        ["Tiempo de solución (s)", float(sv["tiempo_s"])], ["Nodos explorados", sv["nodos"]],
        ["Estado de la relajación continua", sv["lp_estado"]]])
    _ajustar(ws, 20, 90)

    ws = wb.create_sheet("Plan_optimo")
    _tabla(ws, 1, ["ID", "Frente", "Tipo de labor", "t/disparo", "Disparos/mes", "Disparos/día", "Toneladas/día",
                   "Margen US$/día", "Disparos/día (continuo)", "En el máximo permitido"],
           [[p["id"], p["nombre"], p["tipo_labor"], round(p["ton_disparo"], 1), p["d_mes"], round(p["d_int"], 3),
             round(p["ton_int"], 1), round(p["margen_int"], 0), round(p["d_lp"], 3),
             "Sí" if p["en_cota"] else "No"] for p in res["plan"]])
    _ajustar(ws, 12, 34)
    ws.row_dimensions[1].height = 32

    ws = wb.create_sheet("Restricciones")
    filas = [[r["nombre"], r["tipo"], round(r["capacidad"], 2), round(r["uso_int"], 2), round(r["util_int"], 4),
              round(r["util_lp"], 4), "Sí" if r["activa_lp"] else "No", "Sí" if r["activa_int"] else "No",
              round(r["dual"], 3) if r["activa_lp"] or r["dual"] > 0 else 0.0] for r in res["restricciones"]]
    _tabla(ws, 1, ["Restricción", "Tipo", "Capacidad (h/día)", "Uso plan entero (h/día)", "Utilización plan entero",
                   "Utilización relajación continua", "Activa en relajación continua", "Activa en modelo entero",
                   f"Precio sombra ({unidad} por h-equipo/día; solo relajación continua)"], filas,
           resaltar=[i for i, r in enumerate(res["restricciones"]) if r["activa_lp"]])
    for fila in ws.iter_rows(min_row=2, min_col=5, max_col=6):
        for c in fila:
            c.number_format = "0.0%"
    _ajustar(ws, 14, 34)
    ws.row_dimensions[1].height = 60

    ws = wb.create_sheet("Flota_scoops")
    _tabla(ws, 1, ["Concepto", "Valor"], [
        ["Número de scoops", sc["n"]], ["Capacidad de la flota (h/día)", round(sc["capacidad_h"], 2)],
        ["Horas de carguío (h/día)", round(sc["h_carguio"], 3)], ["Horas de limpieza con scoop (h/día)", round(sc["h_limpieza"], 3)],
        ["Horas totales de la flota (h/día)", round(sc["h_total"], 3)], ["Uso de la flota (%)", round(sc["uso_pct"], 2)],
        ["Horas de limpieza con cuadrilla (h/día)", round(sc["h_limpieza_cuadrilla"], 3)],
        ["Toneladas cargadas en el carguío principal (t/día)", round(sc["ton_carguio"], 2)],
        ["Toneladas recogidas en la limpieza final (t/día)", round(sc["ton_limpieza"], 2)],
        ["Toneladas transportadas (t/día)", round(sc["ton_transportadas"], 2)]])
    _ajustar(ws, 20, 60)

    ws = wb.create_sheet("Recomendaciones")
    ws.cell(1, 1, "Recomendaciones").font = Font(bold=True, size=13)
    for i, t in enumerate(res["recomendaciones"], 2):
        ws.cell(i, 1, t).alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 140
    r0 = len(res["recomendaciones"]) + 4
    ws.cell(r0, 1, f"Ganancia al agregar 1 equipo ({unidad}), sin costos incrementales:").font = Font(bold=True)
    for k, e in enumerate(ETAPAS, 1):
        g = res["adicional"][e]
        ws.cell(r0 + k, 1, f"{NOMBRE_ETAPA[e]}: " + ("no aplica / no verificada" if g is None else f"+{g:,.0f}"))

    if esc_res:
        ws = wb.create_sheet("Escenarios")
        _tabla(ws, 1, ["Escenario", "Toneladas/día (plan entero)", "Toneladas/día (continuo)", "Margen US$/día",
                       "Disparos/día", "Cuello de botella", "Variación vs. base (%)", "Estado del solucionador"],
               [[e["nombre"], round(e["ton_int"], 1), round(e["ton_lp"], 1), round(e["margen_int"], 0),
                 round(e["disparos"], 2), e["cuello"], round(e["delta_pct"], 1), e["estado"]] for e in esc_res])
        _ajustar(ws, 14, 60)
        ws.row_dimensions[1].height = 32

    _hojas_datos(wb, datos)
    wb.save(path)
