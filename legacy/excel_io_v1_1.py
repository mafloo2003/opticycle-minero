"""
excel_io.py
===========
Lectura y escritura de la base de datos y de los resultados en Excel (openpyxl).
"""
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from legacy.datos_v1_1 import (DESCRIPCION_MINA, DEFINICION_ETAPAS, ETAPAS, NOMBRE_ETAPA,
                        PARAM_META)
from legacy import modelo_v1_1 as modelo

AZUL = PatternFill("solid", fgColor="1F3864")
GRIS = PatternFill("solid", fgColor="F2F2F2")
BORDE = Border(*(Side(style="thin", color="BFBFBF"),) * 4)

COLS_FRENTES = [
    ("id", "ID"), ("nombre", "Frente"), ("tipo", "Tipo de labor"),
    ("ancho_m", "Ancho (m)"), ("alto_m", "Alto (m)"), ("long_taladro_m", "Long. taladro (m)"),
    ("n_taladros", "N° taladros"), ("eficiencia_avance", "Eficiencia de avance"),
    ("densidad_t_m3", "Densidad (t/m3)"), ("ley_au_gt", "Ley Au (g/t)"),
    ("distancia_m", "Distancia a ore pass (m)"), ("dist_scoop_m", "Acarreo scoop frente-cámara (m)"),
    ("ratio_relleno", "Ratio de relleno"),
    ("disparos_max", "Máx. disparos/día"),
]
TEXTO = {"id", "nombre", "tipo"}


def _tabla(ws, fila0, encabezados, filas):
    """Escribe una tabla con encabezado azul y devuelve la fila siguiente libre."""
    for j, h in enumerate(encabezados, 1):
        c = ws.cell(fila0, j, h)
        c.font, c.fill, c.border = Font(bold=True, color="FFFFFF"), AZUL, BORDE
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, fila in enumerate(filas, fila0 + 1):
        for j, v in enumerate(fila, 1):
            c = ws.cell(i, j, v)
            c.border = BORDE
            if (i - fila0) % 2 == 0:
                c.fill = GRIS
    return fila0 + len(filas) + 2


def _ajustar(ws, minimo=10, maximo=60):
    for col in ws.columns:
        ancho = max((len(str(c.value)) for c in col if c.value is not None), default=0)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(ancho + 2, minimo), maximo)


def _hojas_datos(wb, datos, con_calculos=True):
    ws = wb.create_sheet("Parametros")
    _tabla(ws, 1, ["Clave", "Descripción", "Unidad", "Valor"],
           [[c, d, u, datos["parametros"][c]] for c, d, u, _v in PARAM_META])
    _ajustar(ws)

    ws = wb.create_sheet("Frentes")
    _tabla(ws, 1, [t for _k, t in COLS_FRENTES],
           [[f[k] for k, _t in COLS_FRENTES] for f in datos["frentes"]])
    _ajustar(ws, 12, 34)
    ws.row_dimensions[1].height = 32

    ws = wb.create_sheet("Equipos")
    eq = datos["equipos"]
    _tabla(ws, 1, ["Etapa", "Equipo / recurso", "N° unidades", "Disponibilidad física (DF)",
                   "Utilización (UT)", "Rendimiento", "Unidad rendimiento"],
           [[NOMBRE_ETAPA[e], eq[e]["equipo"], eq[e]["n"], eq[e]["df"], eq[e]["ut"],
             eq[e]["rend"], eq[e]["unidad"]] for e in ETAPAS])
    _ajustar(ws, 12, 40)
    ws.row_dimensions[1].height = 32

    if con_calculos:
        co = modelo.coeficientes(datos)
        ws = wb.create_sheet("Calculos")
        enc = ["ID", "Frente", "Volumen roto (m3/disparo)", "Toneladas (t/disparo)"] + \
              [f"Horas {NOMBRE_ETAPA[e]} (h/disparo)" for e in ETAPAS] + \
              ["Ciclo en el frente (h)", "Valor (US$/t)", "Margen (US$/t)"]
        filas = [[f["id"], f["nombre"], round(f["vol"], 2), round(f["ton"], 1)] +
                 [round(f["h"][e], 3) for e in ETAPAS] +
                 [round(f["t_ciclo"], 3), round(f["valor_t"], 1), round(f["margen_t"], 1)]
                 for f in co["frentes"]]
        fin = _tabla(ws, 1, enc, filas)
        ws.cell(fin, 1, "Capacidad diaria por etapa (horas-equipo/día = N · H · DF · UT)").font = Font(bold=True)
        _tabla(ws, fin + 1, ["Etapa", "Capacidad (h/día)"],
               [[NOMBRE_ETAPA[e], round(co["cap_h"][e], 2)] for e in ETAPAS])
        _ajustar(ws, 12, 30)
        ws.row_dimensions[1].height = 45


def guardar_datos(path, datos):
    """Crea el Excel de la base de datos (con hoja Leeme y hoja de cálculos)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Leeme"
    for i, linea in enumerate(DESCRIPCION_MINA, 1):
        ws.cell(i, 1, linea).font = Font(bold=(i == 1), size=14 if i == 1 else 11)
    r = len(DESCRIPCION_MINA) + 2
    ws.cell(r, 1, "Definición de las etapas del ciclo").font = Font(bold=True)
    for k, e in enumerate(ETAPAS, 1):
        ws.cell(r + k, 1, f"{NOMBRE_ETAPA[e]}: {DEFINICION_ETAPAS[e]}")
    ws.column_dimensions["A"].width = 140
    _hojas_datos(wb, datos)
    wb.save(path)


def leer_datos(path):
    """Lee las hojas Parametros, Frentes y Equipos de un Excel con el formato de la base de datos."""
    wb = load_workbook(path, data_only=True)
    for h in ("Parametros", "Frentes", "Equipos"):
        if h not in wb.sheetnames:
            raise ValueError(f"Falta la hoja '{h}' en el archivo Excel.")

    parametros = {}
    for fila in wb["Parametros"].iter_rows(min_row=2, values_only=True):
        if fila[0]:
            parametros[str(fila[0])] = float(fila[3])
    for c, _d, _u, v in PARAM_META:           # archivos antiguos: completar con valores por defecto
        parametros.setdefault(c, v)
    parametros["guardias_dia"] = int(round(parametros["guardias_dia"]))

    frentes = []
    for fila in wb["Frentes"].iter_rows(min_row=2, values_only=True):
        if not fila[0]:
            continue
        f = {}
        for (k, _t), v in zip(COLS_FRENTES, fila):
            f[k] = str(v) if k in TEXTO else float(150 if v is None and k == "dist_scoop_m" else v)
        f["n_taladros"] = int(round(f["n_taladros"]))
        f["disparos_max"] = float(f["disparos_max"])
        frentes.append(f)

    por_nombre = {NOMBRE_ETAPA[e]: e for e in ETAPAS}
    equipos = {}
    for fila in wb["Equipos"].iter_rows(min_row=2, values_only=True):
        if fila[0] in por_nombre:
            equipos[por_nombre[fila[0]]] = dict(
                equipo=str(fila[1]), n=int(round(float(fila[2]))), df=float(fila[3]),
                ut=float(fila[4]), rend=float(fila[5]), unidad=str(fila[6]))
    faltan = [NOMBRE_ETAPA[e] for e in ETAPAS if e not in equipos]
    if faltan:
        raise ValueError("Faltan equipos para las etapas: " + ", ".join(faltan))
    return {"parametros": parametros, "frentes": frentes, "equipos": equipos}


def exportar_resultados(path, datos, res, esc_res=None):
    """Exporta datos + resultados + escenarios a un solo libro de Excel."""
    unidad = "t/día" if res["objetivo"] == "toneladas" else "US$/día"
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws["A1"] = "RESULTADOS DE LA OPTIMIZACIÓN DEL CICLO MINERO - MINA CERRO ALTO (ficticia)"
    ws["A1"].font = Font(bold=True, size=14)
    obj = "Maximizar toneladas/día" if res["objetivo"] == "toneladas" else "Maximizar margen US$/día"
    resumen = [
        ("Función objetivo", obj),
        ("Producción óptima (plan entero)", f"{res['ton_int']:,.0f} t/día"),
        ("Producción óptima (relajación continua)", f"{res['ton_lp']:,.0f} t/día"),
        ("Margen del plan (US$/día)", f"{res['margen_int']:,.0f}"),
        ("Disparos por mes (total)", res["disparos_mes"]),
        ("Cuello de botella", res["cuello"]),
        ("Horas disponibles por frente y día", res["H"]),
    ]
    for i, (a, b) in enumerate(resumen, 3):
        ws.cell(i, 1, a).font = Font(bold=True)
        ws.cell(i, 2, b)
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 40

    ws = wb.create_sheet("Plan_optimo")
    _tabla(ws, 1, ["ID", "Frente", "t/disparo", "Disparos/mes", "Disparos/día", "Toneladas/día",
                   "Margen US$/día", "Disparos/día (continuo)", "En el máximo permitido"],
           [[p["id"], p["nombre"], round(p["ton_disparo"], 1), p["d_mes"], round(p["d_int"], 2),
             round(p["ton_int"], 1), round(p["margen_int"], 0), round(p["d_lp"], 2),
             "Sí" if p["en_cota"] else "No"] for p in res["plan"]])
    _ajustar(ws, 12, 34)
    ws.row_dimensions[1].height = 32

    ws = wb.create_sheet("Restricciones")
    _tabla(ws, 1, ["Restricción", "Tipo", "Capacidad (h/día)", "Uso plan entero (h/día)",
                   "Utilización plan entero", "Utilización continua", "Holgura (h/día)",
                   f"Precio sombra ({unidad} por h-equipo/día)"],
           [[r["nombre"], r["tipo"], round(r["capacidad"], 2), round(r["uso_int"], 2),
             round(r["util_int"], 4), round(r["util_lp"], 4), round(r["holgura_lp"], 2),
             round(r["dual"], 3)] for r in res["restricciones"]])
    for fila in ws.iter_rows(min_row=2, min_col=5, max_col=6):
        for c in fila:
            c.number_format = "0.0%"
    _ajustar(ws, 14, 34)
    ws.row_dimensions[1].height = 45

    ws = wb.create_sheet("Recomendaciones")
    ws.cell(1, 1, "Recomendaciones").font = Font(bold=True, size=13)
    for i, t in enumerate(res["recomendaciones"], 2):
        c = ws.cell(i, 1, t)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 130
    r0 = len(res["recomendaciones"]) + 4
    ws.cell(r0, 1, f"Ganancia real al agregar 1 equipo ({unidad}):").font = Font(bold=True)
    for k, e in enumerate(ETAPAS, 1):
        ws.cell(r0 + k, 1, f"{NOMBRE_ETAPA[e]}: +{res['adicional'][e]:,.0f}")

    if esc_res:
        ws = wb.create_sheet("Escenarios")
        _tabla(ws, 1, ["Escenario", "Toneladas/día (plan entero)", "Toneladas/día (continuo)",
                       "Margen US$/día", "Disparos/día", "Cuello de botella", "Variación vs. base (%)"],
               [[e["nombre"], round(e["ton_int"], 1), round(e["ton_lp"], 1), round(e["margen_int"], 0),
                 round(e["disparos"], 2), e["cuello"], round(e["delta_pct"], 1)] for e in esc_res])
        _ajustar(ws, 14, 34)
        ws.row_dimensions[1].height = 32

    _hojas_datos(wb, datos)
    wb.save(path)
