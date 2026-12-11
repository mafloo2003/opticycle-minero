"""Importación/exportación Excel: lectura por encabezados, versiones del esquema y migración."""
import pytest
from openpyxl import load_workbook

import excel_io
import modelo
from conftest import DATOS_DIR
from datos_mina import EQUIPOS, ESQUEMA_VERSION, datos_ejemplo

V10 = DATOS_DIR / "Base_datos_V1_0.xlsx"
V11 = DATOS_DIR / "Base_datos_V1_1.xlsx"


def _guardar(datos, tmp_path, nombre="v12.xlsx"):
    p = tmp_path / nombre
    excel_io.guardar_datos(p, datos)
    return p


def test_roundtrip_v1_2(datos, tmp_path):
    d, avisos, version = excel_io.importar_excel(_guardar(datos, tmp_path))
    assert version == "1.3" and avisos == [] and d == datos
    wb = load_workbook(tmp_path / "v12.xlsx")
    assert wb["Meta"]["A1"].value == "esquema_version" and wb["Meta"]["B1"].value == ESQUEMA_VERSION


def test_importa_base_v1_0_sin_keyerror(tmp_path):
    """V1.1 fallaba con KeyError: 'disparos_max' al leer la base V1.0."""
    d, avisos, version = excel_io.importar_excel(V10)
    assert version == "1.0" and modelo.validar_datos(d) == []
    assert {f["id"] for f in d["frentes"]} == {"F1", "F2", "F3", "F4", "F5"}
    assert all(f["disparos_max"] == 2 and f["tipo_labor"] in ("Corte y relleno", "Desarrollo") for f in d["frentes"])
    assert modelo.resolver(d)["solver"]["optima"]


def test_defecto_de_v1_1_reproducido():
    from legacy import excel_io_v1_1
    with pytest.raises(KeyError):
        excel_io_v1_1.leer_datos(str(V10))


def test_v1_0_el_rendimiento_60_th_no_se_interpreta_como_cuchara():
    d, avisos, _ = excel_io.importar_excel(V10)
    c = d["equipos"]["carguio"]
    assert c["unidad"] == "t/cuchara" and c["rend"] == EQUIPOS["carguio"]["rend"] and c["rend"] != 60
    texto = "\n".join(avisos)
    assert "60 t/h" in texto and "PRODUCTIVIDAD" in texto and "NO una capacidad de cuchara" in texto
    assert "LIMPIEZA" in texto and "150 m" in texto                     # reinterpretación y distancia por defecto


def test_importa_base_v1_1_y_avisa_el_cambio_de_limpieza():
    d, avisos, version = excel_io.importar_excel(V11)
    assert version == "1.1" and modelo.validar_datos(d) == []
    assert any("MATERIAL REMANENTE" in a for a in avisos)
    assert d["equipos"]["carguio"]["rend"] == 6.0 and d["frentes"][0]["dist_scoop_m"] == 150


def test_lectura_por_encabezado_no_por_posicion(datos, tmp_path):
    p = _guardar(datos, tmp_path)
    wb = load_workbook(p)
    ws = wb["Frentes"]
    filas = [[c.value for c in fila] for fila in ws.iter_rows()]
    invertidas = [list(reversed(f)) for f in filas]                      # columnas en orden inverso
    for i, fila in enumerate(invertidas, 1):
        for j, v in enumerate(fila, 1):
            ws.cell(i, j, v)
    wb.save(p)
    d, _, _ = excel_io.importar_excel(p)
    assert d == datos


def test_esquema_desconocido_se_rechaza(datos, tmp_path):
    p = _guardar(datos, tmp_path)
    wb = load_workbook(p); wb["Meta"]["B1"] = "9.9"; wb.save(p)
    with pytest.raises(excel_io.ErrorImportacion) as e:
        excel_io.importar_excel(p)
    assert "9.9" in str(e.value) and "no soportado" in str(e.value)


def test_columna_faltante_da_mensaje_claro(datos, tmp_path):
    p = _guardar(datos, tmp_path)
    wb = load_workbook(p); wb["Frentes"]["M1"] = "Otra cosa"; wb.save(p)
    with pytest.raises(excel_io.ErrorImportacion) as e:
        excel_io.importar_excel(p)
    assert "Ratio de relleno" in str(e.value)


def test_hoja_faltante(datos, tmp_path):
    p = _guardar(datos, tmp_path)
    wb = load_workbook(p); del wb["Equipos"]; wb.save(p)
    with pytest.raises(excel_io.ErrorImportacion) as e:
        excel_io.importar_excel(p)
    assert "Equipos" in str(e.value)


def test_unidad_de_carguio_desconocida_en_formato_antiguo(tmp_path):
    wb = load_workbook(V10)
    wb["Equipos"]["G4"] = "kg"
    p = tmp_path / "raro.xlsx"; wb.save(p)
    with pytest.raises(excel_io.ErrorImportacion) as e:
        excel_io.importar_excel(p)
    assert "no reconocida" in str(e.value)


def test_cuchara_de_60_t_en_formato_nuevo_se_rechaza(datos, tmp_path):
    datos["equipos"]["carguio"]["rend"] = 60.0
    p = tmp_path / "x.xlsx"
    wb = load_workbook(_guardar(datos | {}, tmp_path.parent / "x.tmp") if False else _guardar(datos_ejemplo(), tmp_path, "base.xlsx"))
    wb["Equipos"]["F4"] = 60
    wb.save(p)
    with pytest.raises(modelo.ErrorDeValidacion) as e:
        excel_io.importar_excel(p)
    assert "cuchara" in str(e.value)


def test_valores_invalidos_en_el_archivo_se_rechazan(datos, tmp_path):
    p = _guardar(datos, tmp_path)
    wb = load_workbook(p)
    for fila in wb["Parametros"].iter_rows(min_row=2):
        if fila[0].value == "vel_cargado_kmh":
            fila[4].value = -3
    wb.save(p)
    with pytest.raises(modelo.ErrorDeValidacion) as e:
        excel_io.importar_excel(p)
    assert "vel_cargado_kmh" in str(e.value)


def test_texto_en_celda_numerica(datos, tmp_path):
    p = _guardar(datos, tmp_path)
    wb = load_workbook(p); wb["Frentes"]["D2"] = "ancho"; wb.save(p)
    with pytest.raises(excel_io.ErrorImportacion) as e:
        excel_io.importar_excel(p)
    assert "Ancho" in str(e.value) and "fila 2" in str(e.value)


def test_archivo_inexistente(tmp_path):
    with pytest.raises(excel_io.ErrorImportacion):
        excel_io.importar_excel(tmp_path / "no_existe.xlsx")


def test_tipo_de_labor_desconocido_en_formato_antiguo(tmp_path):
    wb = load_workbook(V10)
    wb["Frentes"]["C2"] = "Tajeo por subniveles"
    p = tmp_path / "t.xlsx"; wb.save(p)
    with pytest.raises(excel_io.ErrorImportacion) as e:
        excel_io.importar_excel(p)
    assert "tipo de labor" in str(e.value)


# ----------------------------------------------------------------- exportación
def test_exporta_resultados_vigentes(datos, tmp_path):
    r = modelo.analizar(datos)
    esc = modelo.ejecutar_escenarios(datos, modelo.ESCENARIOS_BASE)
    p = tmp_path / "res.xlsx"
    excel_io.exportar_resultados(p, datos, r, esc)
    wb = load_workbook(p)
    for hoja in ("Resumen", "Solver", "Plan_optimo", "Restricciones", "Flota_scoops", "Recomendaciones", "Escenarios", "Meta"):
        assert hoja in wb.sheetnames
    assert "AGREGADA MENSUAL" in str(wb["Resumen"]["B13"].value)
