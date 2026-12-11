"""
excel_io.py   (V1.3)
====================
Lectura y escritura de la base de datos y de los resultados en Excel.

  • Lectura POR NOMBRE DE ENCABEZADO (no por posición de columna).
  • Versión del esquema: hoja «Meta» (esquema_version). Sin hoja Meta se detecta V1.0 / V1.1 por sus encabezados.
  • Migración EXPLÍCITA V1.0 / V1.1 / V1.2 -> V1.3 con lista de avisos; los formatos no reconocidos se rechazan.
    Una base V1.2 se migra en MODO DE EQUIVALENCIA (mismos resultados): sin dilución, sin costos y sin mínimos técnicos.
  • Todo dato importado pasa por modelo.validar_datos() antes de usarse.
"""
import unicodedata
from copy import deepcopy

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import modelo
from datos_mina import PARAM_NEUTRO_V1_2
from datos_mina import (CAT_IMPRODUCTIVO, CAT_MINIMO, CAT_SEGURIDAD, CAT_TECNICO, COLUMNAS_FRENTE,
                        COLUMNAS_FRENTE_V1_3, DEFINICION_ETAPAS, DESCRIPCION_MINA, EQUIPOS, ESQUEMA_VERSION,
                        ESTADO_FICTICIO, ESTADOS_PARAM, ETAPAS, FRENTE_NEUTRO_V1_2, LINEAS_COSTO, NOMBRE_ETAPA,
                        NOMBRE_LINEA_COSTO, PARAM_CLAVES, PARAM_DEFECTO_V1_2, PARAM_META, TIPO_CYR,
                        TIPO_DESARROLLO, UNIDAD_CUCHARA, estado_por_defecto)

AZUL = PatternFill("solid", fgColor="1F3864")
GRIS = PatternFill("solid", fgColor="F2F2F2")
ROJO = PatternFill("solid", fgColor="F9D9D5")
BORDE = Border(*(Side(style="thin", color="BFBFBF"),) * 4)

VERSIONES_SOPORTADAS = ("1.0", "1.1", "1.2", "1.3")

# clave interna -> encabezado de la hoja Frentes (idéntico en V1.0, V1.1 y V1.2)
ENCABEZADOS_FRENTE = {
    "id": "ID", "nombre": "Frente", "tipo_labor": "Tipo de labor", "ancho_m": "Ancho (m)", "alto_m": "Alto (m)",
    "long_taladro_m": "Long. taladro (m)", "n_taladros": "N° taladros", "eficiencia_avance": "Eficiencia de avance",
    "densidad_t_m3": "Densidad (t/m3)", "ley_au_gt": "Ley Au (g/t)", "distancia_m": "Distancia a ore pass (m)",
    "dist_scoop_m": "Acarreo scoop frente-cámara (m)", "ratio_relleno": "Ratio de relleno",
    "disparos_max": "Máx. disparos/día",
    "dilucion_pct": "Dilución (%)", "recuperacion_minera_pct": "Recuperación minera (%)",
    "avance_min_m_mes": "Avance mínimo (m/mes)", "reserva_mineral_t": "Reserva disponible (t)",
    "limite_explotacion_pct": "Límite de explotación (% de la reserva/mes)",
}
TEXTO = {"id", "nombre", "tipo_labor"}
ENCABEZADOS_EQUIPO = ["Etapa", "Equipo / recurso", "N° unidades", "Disponibilidad física (DF)", "Utilización (UT)",
                      "Rendimiento", "Unidad rendimiento"]
ENCABEZADO_COSTO_EQUIPO = "Costo mensual por unidad (S/mes)"      # nuevo en V1.3


class ErrorImportacion(ValueError):
    """El archivo Excel no se pudo importar (formato incompatible, datos ausentes o inválidos)."""


def _norm(s):
    """Normaliza un encabezado: sin tildes, minúsculas, espacios simples."""
    t = unicodedata.normalize("NFKD", str(s if s is not None else "")).encode("ascii", "ignore").decode()
    # compatibilidad: las bases anteriores rotulaban la moneda como «US$»; ahora es «S/» (soles)
    return " ".join(t.casefold().replace("us$/", "s/").replace("us$", "s/").split())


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
    ws["A2"], ws["B2"] = "aplicacion", "Optimizador del Ciclo de Operaciones Mineras V1.3"
    ws["A3"], ws["B3"] = "alcance", modelo.ALCANCE_MODELO
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 20, 120

    ws = wb.create_sheet("Parametros")
    est = datos.get("estado_parametros") or {}
    _tabla(ws, 1, ["Clave", "Categoría", "Descripción", "Unidad", "Valor", "Estado", "Fuente"],
           [[c, cat, d, u, _f(datos["parametros"][c]), (est.get(c) or {}).get("estado", ESTADO_FICTICIO),
             (est.get(c) or {}).get("fuente", "")] for c, cat, d, u, _v in PARAM_META])
    _ajustar(ws, 12, 70)

    ws = wb.create_sheet("Frentes")
    _tabla(ws, 1, [ENCABEZADOS_FRENTE[k] for k in COLUMNAS_FRENTE],
           [[_f(f[k]) for k in COLUMNAS_FRENTE] for f in datos["frentes"]])
    _ajustar(ws, 12, 34)
    ws.row_dimensions[1].height = 32

    ws = wb.create_sheet("Equipos")
    eq = datos["equipos"]
    _tabla(ws, 1, ENCABEZADOS_EQUIPO + [ENCABEZADO_COSTO_EQUIPO],
           [[NOMBRE_ETAPA[e], eq[e]["equipo"], _f(eq[e]["n"]), _f(eq[e]["df"]), _f(eq[e]["ut"]),
             _f(eq[e]["rend"]), eq[e]["unidad"], _f(eq[e]["costo_mes_usd"])] for e in ETAPAS])
    _ajustar(ws, 12, 52)
    ws.row_dimensions[1].height = 32

    if con_calculos:
        co = modelo.coeficientes(datos)
        ws = wb.create_sheet("Calculos")
        enc = ["ID", "Frente", "Tipo de labor", "Volumen roto (m3/disparo)", "Material manipulado (t/disparo)",
               "Carguío principal (t)", "Remanente a limpieza (t)"] + \
              [f"Horas {NOMBRE_ETAPA[e]} (h/disparo)" for e in ETAPAS] + \
              ["Trabajo secuencial en frente (h)", "Espera de curado (h)", "Ocupación equivalente (h)",
               "Valor (S/t manip.)", "Margen (S/t manip.)", "Clase", "Mineral recuperado (t/disparo)",
               "Desmonte de dilución (t/disparo)", "Desmonte a botadero (t/disparo)", "Ley diluida (g/t)",
               "Fino recuperado (oz/disparo)", "Costo variable (S/disparo)", "Contribución (S/disparo)"]
        filas = [[f["id"], f["nombre"], f["tipo_labor"], round(f["vol"], 2), round(f["ton"], 1),
                  round(f["ton_carg"], 1), round(f["ton_limp"], 1)] +
                 [round(f["h"][e], 3) for e in ETAPAS] +
                 [round(f["t_trab"], 3), round(f["t_espera"], 3), round(f["t_ocup"], 3),
                  round(f["valor_t"], 1), round(f["margen_t"], 1), f["clase"], round(f["ton_mineral"], 1),
                  round(f["ton_desmonte_dilucion"], 1), round(f["ton_desmonte_botadero"], 1), round(f["ley_diluida"], 3),
                  round(f["fino_oz"], 3), round(f["costo_var"], 0), round(f["contribucion"], 0)] for f in co["frentes"]]
        fin = _tabla(ws, 1, enc, filas)
        ws.cell(fin, 1, "Capacidad diaria por etapa (horas-equipo/día = N · H · DF · UT)").font = Font(bold=True)
        _tabla(ws, fin + 1, ["Etapa", "Capacidad (h/día)"],
               [[NOMBRE_ETAPA[e], round(co["cap_h"][e], 2)] for e in ETAPAS])
        _ajustar(ws, 12, 30)
        ws.row_dimensions[1].height = 48


def guardar_datos(path, datos):
    """Crea el Excel de la base de datos (esquema V1.3)."""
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
    for k, cat in enumerate([CAT_SEGURIDAD, CAT_TECNICO, CAT_IMPRODUCTIVO, CAT_MINIMO], 1):
        ws.cell(r + k, 1, f"{cat}: " + ", ".join(c for c, ct, *_ in PARAM_META if ct == cat))
    ws.cell(r + 6, 1, "Estado de los parámetros: «Ficticio» = inventado para el ejemplo; «Validado» exige indicar la fuente.")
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

    Devuelve (datos_V1_3, avisos, version_origen). Lanza ErrorImportacion o modelo.ErrorDeValidacion.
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
    parametros, estado_param = {}, {}
    for f in fil_p:
        clave = str(f["clave"]).strip() if f.get("clave") is not None else ""
        if clave:
            parametros[clave] = _numero(f["valor"], f"Hoja 'Parametros', fila {f['_fila']} ({clave})")
            if "estado" in f and f["estado"] is not None and str(f["estado"]).strip():
                canon = {_norm(e): e for e in ESTADOS_PARAM}.get(_norm(f["estado"]))
                if canon is None:
                    raise ErrorImportacion(f"Hoja 'Parametros', fila {f['_fila']} ({clave}): el estado '{f['estado']}' no es "
                                           f"válido. Use {' o '.join(ESTADOS_PARAM)}.")
                estado_param[clave] = dict(estado=canon, fuente=str(f.get("fuente") or "").strip())

    # --- frentes (por encabezado)
    requeridas = [k for k in COLUMNAS_FRENTE
                  if not (k == "dist_scoop_m" and version in ("1.0", "1.1"))
                  and not (k in COLUMNAS_FRENTE_V1_3 and version != "1.3")]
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
    if version == "1.3" and _norm(ENCABEZADO_COSTO_EQUIPO) not in enc_e:
        faltan.append(ENCABEZADO_COSTO_EQUIPO)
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
            **({"costo_mes_usd": _numero(fila.get(_norm(ENCABEZADO_COSTO_EQUIPO)),
                                        f"Hoja 'Equipos', fila {fila['_fila']} (Costo mensual por unidad)")}
               if version == "1.3" else {}),
            df=_numero(fila[req_e[3]], f"Hoja 'Equipos', fila {fila['_fila']} (DF)"),
            ut=_numero(fila[req_e[4]], f"Hoja 'Equipos', fila {fila['_fila']} (UT)"),
            rend=_numero(fila[req_e[5]], f"Hoja 'Equipos', fila {fila['_fila']} (Rendimiento)"))
    faltan = [NOMBRE_ETAPA[e] for e in ETAPAS if e not in equipos]
    if faltan:
        raise ErrorImportacion("Hoja 'Equipos': faltan las etapas: " + ", ".join(faltan) + ".")

    crudo = {"parametros": parametros, "frentes": frentes, "equipos": equipos}
    if estado_param:
        crudo["estado_parametros"] = estado_param
    datos, avisos = migrar(crudo, version)
    modelo.exigir_datos_validos(datos)
    return datos, avisos, version


def leer_datos(path):
    """Compatibilidad: devuelve solo la base de datos (V1.3)."""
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
    """Lleva una base de datos V1.0 / V1.1 / V1.2 al esquema V1.3. Devuelve (datos, avisos).

    Una base antigua se migra en MODO DE EQUIVALENCIA: los parámetros, frentes y equipos que no existían reciben
    valores NEUTROS (sin dilución, recuperación minera 100 %, sin ley de corte, sin costos específicos, sin mínimos
    técnicos) para que los resultados no cambien. Los avisos indican qué debe completar el usuario.
    """
    if version not in VERSIONES_SOPORTADAS:
        raise ErrorImportacion(f"Esquema '{version}' no soportado.")
    datos = deepcopy(crudo)
    p, frentes, eq = datos["parametros"], datos["frentes"], datos["equipos"]
    avisos = []
    if version == "1.3":
        datos.setdefault("estado_parametros", estado_por_defecto())
        return datos, avisos
    avisos.append(f"Base de datos con esquema V{version} migrada al esquema V{ESQUEMA_VERSION}.")
    if version in ("1.0", "1.1"):
        _migrar_a_v1_2(datos, version, avisos)
    _migrar_a_v1_3(datos, avisos)
    return datos, avisos


def _migrar_a_v1_3(datos, avisos):
    """V1.2 -> V1.3 en modo de equivalencia (valores neutros) y estado «Ficticio» para todos los parámetros."""
    p, frentes, eq = datos["parametros"], datos["frentes"], datos["equipos"]
    for c, v in PARAM_DEFECTO_V1_2.items():
        p.setdefault(c, v)
    for f in frentes:
        for k, v in FRENTE_NEUTRO_V1_2.items():
            f.setdefault(k, v)
    for e in eq.values():
        e.setdefault("costo_mes_usd", 0.0)
    datos.setdefault("estado_parametros", estado_por_defecto())
    avisos.append("MODO DE EQUIVALENCIA V1.2: se asignaron valores neutros a lo nuevo de V1.3 (dilución 0 %, recuperación "
                  "minera 100 %, sin ley de corte, reservas sin límite, sin avance mínimo, sin costos específicos ni fijos; "
                  "costo general de 70 S/t). Los resultados coinciden con los de V1.2. Complete estos datos para usar "
                  "el modelo de mineral, desarrollo y economía de V1.3.")
    avisos.append("PROTECCIÓN DESACTIVADA: los mínimos técnicos de ventilación, desatado, curado y habilitación se "
                  "migraron en 0, por lo que esos tiempos podrían quedar en 0 sin ser rechazados. Configure los mínimos "
                  "según el estándar de la mina y márquelos como «Validado» solo con su fuente.")


def _migrar_a_v1_2(datos, version, avisos):
    """V1.0 / V1.1 -> V1.2 (conserva la lógica de migración de V1.2)."""
    p, frentes, eq = datos["parametros"], datos["frentes"], datos["equipos"]

    # --- parámetros nuevos
    nuevos = [c for c in PARAM_DEFECTO_V1_2 if c not in p and c not in PARAM_NEUTRO_V1_2]
    if "dias_mes" in nuevos:
        avisos.append("Falta 'dias_mes': se asignó el valor por defecto 26 días operativos/mes.")
    if version == "1.0":
        p["limpieza_con_scoop"] = PARAM_DEFECTO_V1_2["limpieza_con_scoop"]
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
        p[c] = PARAM_DEFECTO_V1_2[c]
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
    unidad = "t/día" if res["objetivo"] == "toneladas" else "S/día"
    es_margen = res["objetivo"] == "margen"
    magn = res["solver"].get("magnitud", "Objetivo")
    sv, sc = res["solver"], res["scoops"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws["A1"] = "RESULTADOS DE LA OPTIMIZACIÓN DEL CICLO MINERO - MINA CERRO ALTO (ficticia) - V1.3"
    ws["A1"].font = Font(bold=True, size=14)
    obj = "Maximizar toneladas/día" if res["objetivo"] == "toneladas" else ("Maximizar margen neto S/día (el solver maximiza la contribución; equivale a maximizar el margen neto "
                                                                  "porque los costos fijos son constantes en cada corrida)")
    resumen = [
        ("Función objetivo", obj),
        ("Estado del solucionador", sv["estado"]),
        ("Producción del plan entero", f"{res['ton_int']:,.1f} t/día"),
        ("Cota superior de la relajación continua", f"{res['ton_lp']:,.1f} t/día"),
        ("Margen neto del plan (S/día; contribución − costos fijos)", f"{res['margen_neto_int']:,.0f}"),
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
    ag = res["agregados"]
    r0 = 3 + len(resumen) + 1
    ws.cell(r0, 1, "INDICADORES DEL PLAN (por día)").font = Font(bold=True, size=12)
    ind = [
        ("Material manipulado (todo lo que mueven los equipos)", f"{ag['ton_manipuladas']:,.1f} t/día"),
        ("Mineral aprovechable (objetivo productivo)", f"{ag['ton_mineral']:,.1f} t/día"),
        ("Desmonte (dilución + botadero)", f"{ag['ton_desmonte']:,.1f} t/día"),
        ("Mineral diluido enviado a planta", f"{ag['ton_planta']:,.1f} t/día"),
        ("Ley de diseño → ley diluida", f"{ag['ley_diseno']:.2f} g/t → {ag['ley_diluida']:.2f} g/t"),
        ("Dilución global", f"{ag['dilucion_global_pct']:.1f} %"),
        ("Recuperación minera / metalúrgica", f"{ag['recuperacion_minera_pct']:.1f} % / {ag['recuperacion_metalurgica_pct']:.1f} %"),
        ("Fino recuperado", f"{ag['fino_oz']:,.2f} oz/día"),
        ("Ingresos", f"{ag['ingreso']:,.0f} S/día"),
        ("Costo total (variable + general + fijo + equipos)", f"{ag['costo_total']:,.0f} S/día"),
        ("Contribución (ingresos − costos variables; antes de costos fijos)", f"{ag['contribucion']:,.0f} S/día"),
        ("Costos fijos (equipos + mina)", f"{res['costo_fijo_total']:,.0f} S/día"),
        ("Margen neto (contribución − costos fijos)", f"{ag['margen_neto']:,.0f} S/día"),
        ("Costo unitario por t de mineral", f"{ag['costo_usd_t_mineral']:,.1f} S/t"),
    ]
    for i, (a, b) in enumerate(ind, r0 + 1):
        ws.cell(i, 1, a).font = Font(bold=True)
        ws.cell(i, 2, b)
    rr = r0 + len(ind) + 2
    ws.cell(rr, 1, "Limitante principal (análisis conjunto)").font = Font(bold=True)
    lim = res.get("limitantes")
    ws.cell(rr, 2, (f"{lim['principal']['nombre']} [{lim['principal']['tipo']}]" if lim and lim["principal"] else "—"))
    ws.cell(rr + 1, 1, "Avisos sobre los datos").font = Font(bold=True)
    c = ws.cell(rr + 1, 2, "\n".join(res.get("advertencias", [])) or "ninguno")
    c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 110

    ws = wb.create_sheet("Solver")
    _tabla(ws, 1, ["Concepto", "Valor"], [
        ["Estado (modelo entero)", sv["estado"]], ["Mensaje de HiGHS", sv["mensaje"]],
        ["Solución óptima probada", "Sí" if sv["optima"] else "NO"], ["Solución factible", "Sí" if sv["factible"] else "NO"],
        ["Restricciones verificadas tras la solución", "Sí" if sv["verificada"] else "NO"],
        ["Violación máxima (relativa)", float(sv["max_violacion"])],
        [f"Valor del plan - {magn} ({unidad})", float(sv["valor"])],
        [f"Cota de la relajación continua - {magn} ({unidad})", float(sv["cota_relajacion"])],
        [f"Cota dual del MILP - {magn} ({unidad})", float(sv["cota_milp"])], [f"Cota usada - {magn} ({unidad})", float(sv["cota"])],
        *([[f"Costos fijos constantes en la corrida (S/día)", float(sv["costo_fijo_total"])],
           ["Valor del plan - margen neto (S/día)", float(sv["valor_margen_neto"])],
           ["Cota usada - margen neto (S/día)", float(sv["cota_margen_neto"])],
           ["Brecha relativa sobre el margen neto", float(sv["brecha_rel_margen_neto"])]] if es_margen else []),
        [f"Brecha absoluta ({unidad})", float(sv["brecha_abs"])], [f"Brecha relativa (sobre {magn})", float(sv["brecha_rel"])],
        ["Tiempo de solución (s)", float(sv["tiempo_s"])], ["Nodos explorados", sv["nodos"]],
        ["Estado de la relajación continua", sv["lp_estado"]]])
    _ajustar(ws, 20, 90)

    ws = wb.create_sheet("Plan_optimo")
    _tabla(ws, 1, ["ID", "Frente", "Tipo de labor", "t/disparo", "Disparos/mes", "Disparos/día", "Toneladas/día",
                   "Contribución S/día (antes de costos fijos)", "Disparos/día (continuo)", "En el máximo permitido", "Clase", "Material manipulado (t/día)",
                   "Desmonte (t/día)", "Ley diluida (g/t)", "Fino (oz/día)", "Avance (m/mes)", "Avance mínimo (m/mes)",
                   "Cumple avance mínimo", "Reserva usada (t/mes)", "Reserva disponible (t)", "Origen del tope"],
           [[p["id"], p["nombre"], p["tipo_labor"], round(p["ton_disparo"], 1), p["d_mes"], round(p["d_int"], 3),
             round(p["ton_int"], 1), round(p["contribucion_int"], 0), round(p["d_lp"], 3),
             "Sí" if p["en_cota"] else "No", p["clase"], round(p["ton_manip_int"], 1), round(p["ton_desmonte_int"], 1),
             round(p["ley_diluida"], 3), round(p["fino_oz_int"], 3), round(p["avance_m_mes"], 1),
             p["avance_min_m_mes"], "Sí" if p["cumple_avance"] else "NO", round(p["reserva_usada_t"], 0),
             p["reserva_mineral_t"], p["cota_origen"]] for p in res["plan"]])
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

    ws = wb.create_sheet("Mineral_y_leyes")
    ws.cell(1, 1, "Balance de masas y de contenido metálico del plan (por día)").font = Font(bold=True, size=13)
    _tabla(ws, 3, ["Concepto", "Valor", "Unidad"], [
        ["Material de diseño in situ del mineral", round(ag["ton_insitu_mineral"], 2), "t/día"],
        ["Mineral recuperado (recuperación minera)", round(ag["ton_mineral"], 2), "t/día"],
        ["Desmonte de dilución", round(ag["ton_desmonte_dilucion"], 2), "t/día"],
        ["Desmonte a botadero (frentes bajo ley de corte)", round(ag["ton_desmonte_botadero"], 2), "t/día"],
        ["TOTAL MANIPULADO = mineral + desmonte de dilución + desmonte a botadero", round(ag["ton_manipuladas"], 2), "t/día"],
        ["Mineral diluido enviado a planta", round(ag["ton_planta"], 2), "t/día"],
        ["Ley de diseño", round(ag["ley_diseno"], 3), "g/t"], ["Ley diluida", round(ag["ley_diluida"], 3), "g/t"],
        ["Dilución global (desmonte / (mineral + desmonte))", round(ag["dilucion_global_pct"], 2), "%"],
        ["Recuperación minera (mineral recuperado / mineral de diseño)", round(ag["recuperacion_minera_pct"], 2), "%"],
        ["Recuperación metalúrgica (planta)", round(ag["recuperacion_metalurgica_pct"], 2), "%"],
        ["Metal de diseño en los frentes", round(ag["metal_diseno_g"], 1), "g Au/día"],
        ["Metal perdido en la mina (pérdida minera)", round(ag["metal_perdido_g"], 1), "g Au/día"],
        ["Metal en desmonte a botadero", round(ag["metal_botadero_g"], 1), "g Au/día"],
        ["Metal que llega a planta", round(ag["metal_planta_g"], 1), "g Au/día"],
        ["Fino recuperado en planta", round(ag["fino_g"], 1), "g Au/día"],
        ["Metal en relaves", round(ag["relave_g"], 1), "g Au/día"],
        ["Fino recuperado", round(ag["fino_oz"], 3), "oz/día"],
        ["Cierre de balances de masa y metal", "Sí" if ag["balance_ok"] else "NO", ""]])
    _ajustar(ws, 20, 80)

    ws = wb.create_sheet("Economia")
    ws.cell(1, 1, "Modelo económico del plan (S/ por día operativo)").font = Font(bold=True, size=13)
    filas_e = [["Ingresos por fino (precio · fino recuperado)", round(ag["ingreso"], 0)]]
    filas_e += [[f"Costo variable - {NOMBRE_LINEA_COSTO[k]}", round(-ag["costos_variables"][k], 0)] for k in LINEAS_COSTO]
    filas_e += [["= CONTRIBUCIÓN (ingresos − costos variables; antes de costos fijos)", round(ag["contribucion"], 0)],
                ["Costo mensual de los equipos / días operativos", round(-ag["costo_fijo_equipos"], 0)],
                ["Costo fijo de mina / días operativos", round(-ag["costo_fijo_mina"], 0)],
                ["= MARGEN NETO", round(ag["margen_neto"], 0)],
                ["Costo total por t de mineral (S/t)", round(ag["costo_usd_t_mineral"], 2)],
                ["Costo total por t manipulada (S/t)", round(ag["costo_usd_t_manipulada"], 2)]]
    _tabla(ws, 3, ["Concepto", "S/día"], filas_e)
    ws.cell(len(filas_e) + 6, 1, "Regla anti doble contabilización: el costo general (S/t manipulada) solo cubre lo NO "
                                 "desglosado; cada línea específica se cobra una vez sobre su base física; el costo de los "
                                 "equipos se cuenta solo como costo mensual por unidad.")
    _ajustar(ws, 20, 80)

    amp = res.get("ampliaciones")
    if amp:
        ws = wb.create_sheet("Ampliaciones")
        _tabla(ws, 1, ["Ampliación", "Δ mineral (t/día)", "Δ fino (oz/día)", "Δ ingresos (S/día)",
                       "Δ costo variable (S/día)", "Δ costo equipos (S/día)", "Costo adicional (S/día)",
                       "Margen neto incremental (S/día)", "Costo por t adicional (S/t)", "Solución óptima",
                       "Δ contribución (S/día)"],
               [[f["nombre"], round(f["delta_mineral"], 2), round(f["delta_fino_oz"], 3), round(f["delta_ingreso"], 0),
                 round(f["delta_costo_variable"], 0), round(f["delta_costo_equipos"], 0), round(f["costo_adicional"], 0),
                 round(f["margen_incremental"], 0),
                 round(f["costo_por_t_adicional"], 2) if f["costo_por_t_adicional"] is not None else "—",
                 "Sí" if f["optima"] else "NO", round(f["delta_contribucion"], 0)] for f in amp["filas"] if f["valida"]])
        _ajustar(ws, 16, 34)
        ws.row_dimensions[1].height = 48

    if lim:
        ws = wb.create_sheet("Limitantes")
        _tabla(ws, 1, ["Restricción", "Tipo", "Activa en relajación continua", "Uso (%)", "Precio sombra",
                       f"Aumento de {lim['magnitud']} al relajar {lim['relajacion']:.0%} ({unidad})"
                       + ("; = Δ margen neto" if es_margen else ""),
                       "Aumento relativo (%)" + (" (sobre margen neto)" if es_margen else "")],
               [[x["nombre"], x["tipo"], "Sí" if x["activa"] else "No", round(x["uso_pct"], 1), round(x["dual"], 3),
                 round(x["ganancia"], 3), "n/d" if x["ganancia_rel_pct"] is None else round(x["ganancia_rel_pct"], 3)]
                for x in lim["filas"]])
        fin = len(lim["filas"]) + 4
        ws.cell(fin, 1, "Metas de avance mínimo (obligaciones)").font = Font(bold=True)
        _tabla(ws, fin + 1, ["Meta", "Mínimo (m/mes)", "Disparos mínimos/mes", "Disparos del plan", "Activa",
                             f"Costo de oportunidad ({unidad})"],
               [[o["nombre"], o["metros_min"], o["disparos_min"], o["disparos_plan"], "Sí" if o["activa"] else "No",
                 round(o["costo_oportunidad"], 3)] for o in lim["obligaciones"]])
        _ajustar(ws, 16, 44)
        ws.row_dimensions[1].height = 48

    ws = wb.create_sheet("Recomendaciones")
    ws.cell(1, 1, "Recomendaciones").font = Font(bold=True, size=13)
    for i, t in enumerate(res["recomendaciones"], 2):
        ws.cell(i, 1, t).alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 140
    r0 = len(res["recomendaciones"]) + 4
    ws.cell(r0, 1, f"Ganancia al agregar 1 equipo ({unidad}), sin costos incrementales:").font = Font(bold=True)
    for k, e in enumerate(ETAPAS, 1):
        g = res.get("adicional", {}).get(e)
        ws.cell(r0 + k, 1, f"{NOMBRE_ETAPA[e]}: " + ("no aplica / no verificada" if g is None else f"+{g:,.0f}"))

    if esc_res:
        ws = wb.create_sheet("Escenarios")
        _tabla(ws, 1, ["Escenario", "Toneladas/día (plan entero)", "Toneladas/día (continuo)", "Contribución S/día (antes de costos fijos)",
                       "Disparos/día", "Cuello de equipos", "Variación vs. base del objetivo comparado (%)", "Estado del solucionador",
                       "Material manipulado (t/día)", "Fino (oz/día)", "Costo total (S/día)", "Margen neto (S/día)",
                       "Costos fijos (S/día)", "Objetivo comparado", "Valor del objetivo comparado", "Variación absoluta vs. base"],
               [[e["nombre"], round(e["ton_int"], 1), round(e["ton_lp"], 1), round(e["contribucion_int"], 0),
                 round(e["disparos"], 2), e["cuello"], "n/d" if e["delta_pct"] is None else round(e["delta_pct"], 1), e["estado"],
                 round(e["manipulado"], 1), round(e["fino_oz"], 2), round(e["costo_total"], 0), round(e["margen_neto"], 0),
                 round(e["costo_fijo_total"], 0), f"{e['objetivo_comparado']} ({e['objetivo_unidad']})",
                 round(e["valor_objetivo"], 2), round(e["delta_abs"], 2)]
                for e in esc_res])
        _ajustar(ws, 14, 60)
        ws.row_dimensions[1].height = 32

    _hojas_datos(wb, datos)
    wb.save(path)
