"""V1.5.1 - moneda en soles (S/) y compatibilidad con bases que usan «US$» en los encabezados."""
import pathlib

import openpyxl
import pytest

import excel_io
import modelo
import sustentacion
from datos_mina import PARAM_META, datos_ejemplo

RAIZ = pathlib.Path(__file__).resolve().parents[1]


def test_unidades_de_parametros_en_soles():
    unidades = [m[3] for m in PARAM_META]
    assert not any("US$" in u for u in unidades)
    assert any(u.startswith("S/") for u in unidades)


def test_excel_exportado_sin_dolares(tmp_path):
    d = datos_ejemplo()
    res = modelo.analizar(d, "margen")
    esc = modelo.ejecutar_escenarios(d, modelo.ESCENARIOS_BASE[:2], "margen")
    ruta = tmp_path / "r.xlsx"
    excel_io.exportar_resultados(str(ruta), d, res, esc)
    textos = [str(c.value) for ws in openpyxl.load_workbook(str(ruta)) for f in ws.iter_rows() for c in f if isinstance(c.value, str)]
    assert not any("US$" in t for t in textos)
    assert any("S/" in t for t in textos)


def test_motor_y_textos_sin_dolares(datos_v13):
    r = modelo.analizar(datos_v13, "margen")
    assert r["solver"]["unidad"] == "S/día" and "US$" not in modelo.TEXTO_MODELO
    assert not any("US$" in x for x in r["recomendaciones"])
    labels = [f[0] for f in sustentacion.comparar(datos_v13, {}, "toneladas")[3]]
    assert not any("US$" in x for x in labels)
    assert "Costo total por t alimentada a planta (S/t)" in labels      # rótulo corregido


def test_base_antigua_con_encabezado_us_dolar_se_importa(tmp_path):
    d = datos_ejemplo()
    ruta = tmp_path / "vieja.xlsx"
    excel_io.guardar_datos(str(ruta), d)
    wb = openpyxl.load_workbook(str(ruta))
    ws = wb["Equipos"]
    for c in ws[1]:
        if c.value and "S/mes" in str(c.value):
            c.value = str(c.value).replace("S/mes", "US$/mes")
    wb.save(str(ruta))
    d2, _avisos, version = excel_io.importar_excel(str(ruta))
    assert version == "1.3" and d2["equipos"] == d["equipos"]


def test_base_entregada_se_reimporta():
    d, _a, v = excel_io.importar_excel(str(RAIZ / "Base_de_datos_Mina_Cerro_Alto.xlsx"))
    assert v == "1.3" and d == datos_ejemplo()
