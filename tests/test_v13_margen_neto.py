"""Contribución vs margen neto: los escenarios económicos se comparan por MARGEN NETO, nunca por contribución."""
from copy import deepcopy

import openpyxl
import pytest

import excel_io
import modelo
from datos_mina import datos_ejemplo

ESC = modelo.ESCENARIOS_BASE


@pytest.fixture
def d():
    return datos_ejemplo()


# ---------------------------------------------------------------- caso reportado por la auditoría
def test_mas_un_jumbo_pierde_margen_neto_aunque_la_contribucion_no_cambie(d):
    base, jumbo = modelo.ejecutar_escenarios(d, ESC[:2], "margen")
    assert base["contribucion_int"] == pytest.approx(141278.079574, abs=1e-3)
    assert jumbo["contribucion_int"] == pytest.approx(141278.079574, abs=1e-3)
    assert base["margen_neto"] == pytest.approx(127470.387266, abs=1e-3)
    assert jumbo["margen_neto"] == pytest.approx(126008.848805, abs=1e-3)
    assert jumbo["delta_abs"] == pytest.approx(-1461.54, abs=0.01)
    assert jumbo["delta_pct"] == pytest.approx(-1461.5385 / 127470.3873 * 100, abs=1e-6) and jumbo["delta_pct"] < 0
    assert jumbo["delta_pct"] != 0.0          # antes se reportaba 0 %


def test_margen_int_de_escenarios_es_margen_neto(d):
    for e in modelo.ejecutar_escenarios(d, ESC[:3], "margen"):
        assert e["margen_int"] == pytest.approx(e["margen_neto"], rel=1e-12)
        assert e["margen_neto"] == pytest.approx(e["contribucion_int"] - e["costo_fijo_total"], rel=1e-9)
        assert e["valor_objetivo"] == pytest.approx(e["margen_neto"], rel=1e-12)
        assert "Margen neto" in e["objetivo_comparado"]


def test_escenarios_de_toneladas_se_comparan_por_mineral(d):
    e = modelo.ejecutar_escenarios(d, ESC[:2], "toneladas")
    assert e[0]["valor_objetivo"] == pytest.approx(e[0]["ton_int"]) and e[0]["objetivo_unidad"] == "t/día"
    assert e[0]["delta_pct"] == 0.0 and e[0]["delta_abs"] == 0.0


# ---------------------------------------------------------------- estructura de resultados
def test_resultado_separa_contribucion_costos_fijos_y_margen_neto(d):
    r = modelo.resolver(d, "margen")
    assert r["contribucion_int"] == pytest.approx(r["agregados"]["contribucion"], rel=1e-9)
    assert r["costo_fijo_total"] == pytest.approx(r["costo_fijo_equipos"] + r["costo_fijo_mina"], rel=1e-12)
    assert r["margen_neto_int"] == pytest.approx(r["contribucion_int"] - r["costo_fijo_total"], rel=1e-9)
    assert r["margen_int"] == pytest.approx(r["margen_neto_int"], rel=1e-12)
    # el plan por frente solo tiene contribución (los costos fijos no se asignan a frentes)
    assert sum(p["contribucion_int"] for p in r["plan"]) == pytest.approx(r["contribucion_int"], rel=1e-9)


def test_valores_objetivo_cotas_y_brechas_con_unidades_y_etiquetas(d):
    r = modelo.resolver(d, "margen")
    sv, fijo = r["solver"], r["costo_fijo_total"]
    assert "Contribución" in sv["magnitud"] and sv["unidad"] == "S/día"
    assert sv["valor"] == pytest.approx(r["contribucion_int"], rel=1e-8)
    assert sv["valor_margen_neto"] == pytest.approx(sv["valor"] - fijo, rel=1e-12)
    assert sv["cota_margen_neto"] == pytest.approx(sv["cota"] - fijo, rel=1e-12)
    assert r["obj_lp_margen_neto"] == pytest.approx(r["obj_lp"] - fijo, rel=1e-12)
    assert r["obj_int_margen_neto"] == pytest.approx(r["margen_neto_int"], rel=1e-8)
    assert r["obj_lp_margen_neto"] >= r["obj_int_margen_neto"] - 1e-6
    assert sv["brecha_rel_margen_neto"] >= 0
    assert "Margen neto" in r["comparacion_magnitud"]


def test_objetivo_toneladas_no_tiene_magnitudes_de_margen(d):
    r = modelo.resolver(d, "toneladas")
    assert r["solver"]["unidad"] == "t/día" and r["solver"]["valor_margen_neto"] is None
    assert r["obj_lp_margen_neto"] is None
    assert r["margen_neto_int"] == pytest.approx(r["agregados"]["margen_neto"])


def test_formulacion_equivalente_con_costos_fijos_constantes(d):
    """Maximizar contribución y maximizar margen neto dan el mismo plan: los costos fijos no dependen de d_f."""
    r = modelo.resolver(d, "margen")
    d2 = deepcopy(d)
    d2["parametros"]["costo_fijo_mina_mes_usd"] = 5e6          # costo fijo enorme: el plan no puede cambiar
    r2 = modelo.resolver(d2, "margen")
    assert [p["d_mes"] for p in r["plan"]] == [p["d_mes"] for p in r2["plan"]]
    assert r2["contribucion_int"] == pytest.approx(r["contribucion_int"], rel=1e-9)
    assert r2["margen_neto_int"] < r["margen_neto_int"]


def test_ampliaciones_delta_margen_neto_y_contribucion(d):
    r = modelo.analizar(d, "margen")
    a0 = r["agregados"]
    for f in r["ampliaciones"]["filas"]:
        if f["valida"]:
            assert f["delta_margen_neto"] == pytest.approx(f["margen_incremental"], rel=1e-9)
            assert f["delta_obj"] == pytest.approx(f["delta_margen_neto"], rel=1e-9)
            assert f["delta_margen_neto"] == pytest.approx(f["delta_contribucion"] - f["delta_costo_equipos"], rel=1e-9)
    # +1 perforación: misma contribución, margen neto menor en el costo de la unidad
    j = next(f for f in r["ampliaciones"]["filas"] if f["nombre"] == "+1 Perforación")
    assert j["delta_contribucion"] == pytest.approx(0.0, abs=1e-6)
    assert j["delta_margen_neto"] == pytest.approx(-1461.54, abs=0.01)
    assert r["adicional"]["perforacion"] == pytest.approx(-1461.54, abs=0.01)


def test_recomendaciones_no_llaman_ampliacion_productiva_a_una_perdida(d):
    txt = "\n".join(modelo.analizar(d, "margen")["recomendaciones"])
    assert "contribución" in txt and "margen neto" in txt
    assert "sin considerar costos incrementales" not in txt


# ---------------------------------------------------------------- variaciones con base negativa o cero
def test_variacion_pct_base_positiva_negativa_y_cero():
    f = modelo._variacion_pct
    assert f(110.0, 100.0) == pytest.approx(10.0)
    assert f(-50.0, -100.0) == pytest.approx(50.0)       # pérdida menor = mejora positiva
    assert f(-150.0, -100.0) == pytest.approx(-50.0)     # pérdida mayor = deterioro
    assert f(20.0, -100.0) == pytest.approx(120.0)
    assert f(10.0, 0.0) is None and f(0.0, 0.0) is None


def test_escenarios_con_margen_neto_base_negativo(d):
    d["parametros"]["costo_fijo_mina_mes_usd"] = 1.0e7           # margen neto base negativo
    base, jumbo = modelo.ejecutar_escenarios(d, ESC[:2], "margen")
    assert base["margen_neto"] < 0
    assert jumbo["delta_abs"] < 0 and jumbo["delta_pct"] < 0     # perder más dinero es un deterioro, no «mejora»


def test_escenarios_con_base_cero_no_inventan_porcentaje(d):
    d["frentes"] = [dict(f, ley_au_gt=0.01) for f in d["frentes"]]   # todo bajo la ley de corte: mineral 0
    e = modelo.ejecutar_escenarios(d, ESC[:2], "toneladas")
    assert e[0]["valor_objetivo"] == 0 and e[1]["delta_pct"] is None and e[1]["delta_abs"] == 0


# ---------------------------------------------------------------- Excel
def _hoja(ws):
    return [[c.value for c in fila] for fila in ws.iter_rows()]


def test_excel_no_presenta_contribucion_como_margen_neto(tmp_path, d):
    res = modelo.analizar(d, "margen")
    esc = modelo.ejecutar_escenarios(d, ESC[:2], "margen")
    ruta = tmp_path / "r.xlsx"
    excel_io.exportar_resultados(str(ruta), d, res, esc)
    wb = openpyxl.load_workbook(str(ruta))

    resumen = {f[0]: f[1] for f in _hoja(wb["Resumen"]) if f[0]}
    assert "Margen del plan (S/día)" not in resumen
    assert resumen["Margen neto del plan (S/día; contribución − costos fijos)"] == f"{res['margen_neto_int']:,.0f}"
    assert resumen["Contribución (ingresos − costos variables; antes de costos fijos)"].startswith(f"{res['contribucion_int']:,.0f}")
    assert resumen["Costos fijos (equipos + mina)"].startswith(f"{res['costo_fijo_total']:,.0f}")
    assert "margen neto" in resumen["Función objetivo"].lower() and "contribución" in resumen["Función objetivo"].lower()

    plan = _hoja(wb["Plan_optimo"])
    assert plan[0][7].startswith("Contribución") and "antes de costos fijos" in plan[0][7]
    assert plan[1][7] == round(res["plan"][0]["contribucion_int"], 0)

    filas = _hoja(wb["Escenarios"])
    enc = filas[0]
    assert enc[3].startswith("Contribución") and "Margen neto (S/día)" in enc
    jum = filas[2]
    assert jum[3] == round(esc[1]["contribucion_int"], 0)
    assert jum[enc.index("Margen neto (S/día)")] == round(esc[1]["margen_neto"], 0)
    assert jum[enc.index("Variación absoluta vs. base")] == round(esc[1]["delta_abs"], 2)
    assert jum[6] == round(esc[1]["delta_pct"], 1) and jum[6] < 0

    solver = {f[0]: f[1] for f in _hoja(wb["Solver"]) if f[0]}
    assert any("Contribución" in k for k in solver if k.startswith("Valor del plan"))
    assert solver["Valor del plan - margen neto (S/día)"] == pytest.approx(res["solver"]["valor_margen_neto"])

    amp = _hoja(wb["Ampliaciones"])[0]
    assert "Margen neto incremental (S/día)" in amp and "Δ contribución (S/día)" in amp


def test_excel_variacion_no_definida_se_marca_nd(tmp_path, d):
    d["frentes"] = [dict(f, ley_au_gt=0.01) for f in d["frentes"]]
    res = modelo.analizar(d, "toneladas")
    esc = modelo.ejecutar_escenarios(d, ESC[:2], "toneladas")
    ruta = tmp_path / "r.xlsx"
    excel_io.exportar_resultados(str(ruta), d, res, esc)
    assert _hoja(openpyxl.load_workbook(str(ruta))["Escenarios"])[2][6] == "n/d"
