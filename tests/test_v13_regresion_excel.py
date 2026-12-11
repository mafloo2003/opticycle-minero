"""V1.3 - regresión contra V1.2 (código congelado), migración de bases antiguas y Excel V1.3."""
import pathlib

import pytest

import excel_io
import modelo
from datos_mina import datos_equivalente_v1_2, datos_ejemplo
from legacy import datos_v1_2, modelo_v1_2

DATA = pathlib.Path(__file__).resolve().parent / "data"


@pytest.mark.parametrize("obj", ["toneladas", "margen"])
def test_modo_equivalencia_reproduce_v1_2(obj):
    nuevo = modelo.resolver(datos_equivalente_v1_2(), obj)
    viejo = modelo_v1_2.resolver(datos_v1_2.datos_ejemplo(), obj)
    assert nuevo["obj_int"] == pytest.approx(viejo["obj_int"], rel=1e-9)
    assert nuevo["obj_lp"] == pytest.approx(viejo["obj_lp"], rel=1e-9)


def test_cifras_v1_2_se_mantienen_en_equivalencia():
    r = modelo.resolver(datos_equivalente_v1_2())
    assert r["ton_int"] == pytest.approx(747.2853173077, abs=1e-6)
    assert r["ton_lp"] == pytest.approx(748.9265466977, abs=1e-6)
    assert r["disparos_mes"] == 177


def test_un_jumbo_adicional_igual_que_v1_2():
    d = datos_equivalente_v1_2()
    nuevo = modelo.resolver(modelo.aplicar_ajustes(d, dict(modelo.ESCENARIOS_BASE[1])))["ton_int"]
    assert nuevo == pytest.approx(785.56, abs=0.01)


def test_los_numeros_por_defecto_cambian_por_diseno():
    r = modelo.resolver(datos_ejemplo())
    assert r["ton_int"] < 747.0           # dilución, recuperación minera, ley de corte y metas de desarrollo
    assert r["ton_int"] == pytest.approx(593.33, abs=0.01)


# ------------------------------------------------------------------ Excel
def test_roundtrip_v1_3(tmp_path):
    d = datos_ejemplo()
    ruta = tmp_path / "bd.xlsx"
    excel_io.guardar_datos(str(ruta), d)
    d2, avisos, version = excel_io.importar_excel(str(ruta))
    assert version == "1.3" and not avisos and d2 == d


def test_estado_y_fuente_sobreviven_al_excel(tmp_path):
    d = datos_ejemplo()
    d["estado_parametros"]["precio_oro_usd_oz"] = {"estado": "Validado", "fuente": "LBMA 2026"}
    ruta = tmp_path / "bd.xlsx"
    excel_io.guardar_datos(str(ruta), d)
    d2, _a, _v = excel_io.importar_excel(str(ruta))
    assert d2["estado_parametros"]["precio_oro_usd_oz"] == {"estado": "Validado", "fuente": "LBMA 2026"}


def test_importar_v1_2_migra_en_modo_equivalencia():
    d, avisos, version = excel_io.importar_excel(str(DATA / "Base_datos_V1_2.xlsx"))
    assert version == "1.2"
    assert any("EQUIVALENCIA" in a.upper() for a in avisos)
    assert any("PROTECCIÓN DESACTIVADA" in a for a in avisos)
    assert modelo.resolver(d)["ton_int"] == pytest.approx(747.2853173077, abs=1e-6)


@pytest.mark.parametrize("nombre,version", [("Base_datos_V1_0.xlsx", "1.0"), ("Base_datos_V1_1.xlsx", "1.1")])
def test_importar_bases_antiguas(nombre, version):
    d, avisos, v = excel_io.importar_excel(str(DATA / nombre))
    assert v == version and avisos
    assert modelo.validar_datos(d) == []
    assert modelo.resolver(d)["solver"]["factible"]


def test_exportar_resultados_tiene_hojas_nuevas(tmp_path):
    import openpyxl
    d = datos_ejemplo()
    r = modelo.analizar(d)
    ruta = tmp_path / "res.xlsx"
    esc = modelo.ejecutar_escenarios(d, modelo.ESCENARIOS_BASE[:2])
    excel_io.exportar_resultados(str(ruta), d, r, esc)
    hojas = openpyxl.load_workbook(str(ruta)).sheetnames
    for h in ("Resumen", "Plan_optimo", "Mineral_y_leyes", "Economia", "Ampliaciones", "Limitantes", "Escenarios", "Calculos"):
        assert h in hojas, h


def test_el_ejemplo_se_reimporta_desde_el_archivo_entregado():
    ruta = pathlib.Path(__file__).resolve().parents[1] / "Base_de_datos_Mina_Cerro_Alto.xlsx"
    if ruta.exists():
        d, avisos, v = excel_io.importar_excel(str(ruta))
        assert v == "1.3" and d == datos_ejemplo()


# ------------------------------------------------------------------ build_exe.bat (revisión estática)
def test_build_exe_bat_usa_python_312_y_venv():
    txt = (pathlib.Path(__file__).resolve().parents[1] / "build_exe.bat").read_text(encoding="utf-8", errors="replace")
    assert "py -3.12" in txt
    for malo in ("\npy -m ", "\npy app.py", " py -m pip", " py -m PyInstaller"):
        assert malo not in txt
    assert "--only-binary=:all:" in txt and ".venv_build" in txt
    assert '"%PYV%" -m PyInstaller' in txt
    assert txt.count("if errorlevel 1") >= 7
    assert "del /f /q dist\\OptimizadorMinero.exe" in txt and "--autotest" in txt


def test_requirements_fijados():
    txt = (pathlib.Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8")
    lineas = [l.strip() for l in txt.splitlines() if l.strip() and not l.startswith("#")]
    assert lineas and all("==" in l for l in lineas)
