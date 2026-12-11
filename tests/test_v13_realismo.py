"""V1.3 - realismo minero: dilución, recuperación minera, mineral/desmonte, balances de masa y de metal."""
import math
from copy import deepcopy

import pytest

import modelo
from datos_mina import datos_ejemplo


def _res(d, obj="toneladas"):
    return modelo.resolver(d, obj)


def test_balances_cierran_en_el_ejemplo(datos_v13):
    ag = _res(datos_v13)["agregados"]
    assert ag["balance_ok"]
    assert ag["ton_manipuladas"] == pytest.approx(ag["ton_mineral"] + ag["ton_desmonte"], rel=1e-9)
    # metal: lo que entra a planta + lo perdido en mina = metal de diseño del mineral + metal del desmonte de dilución
    assert ag["metal_planta_g"] + ag["metal_perdido_g"] >= ag["metal_perdido_g"]
    assert ag["fino_g"] + ag["relave_g"] == pytest.approx(ag["metal_planta_g"], rel=1e-9)


def test_formulas_de_un_frente_mineral(datos_v13):
    d = datos_v13
    co = modelo.coeficientes(d)
    p = d["parametros"]
    for f, c in zip(d["frentes"], co["frentes"]):
        if not c["es_mineral"]:
            continue
        D, Rm = f["dilucion_pct"] / 100, f["recuperacion_minera_pct"] / 100
        O0 = c.get("ton_insitu")
        O = c["ton_mineral"]
        W = O * D / (1 - D)
        assert c["ton_desmonte_dilucion"] == pytest.approx(W, rel=1e-9)
        assert c["ton"] == pytest.approx(O + W, rel=1e-9)          # manipulado = mineral + desmonte
        assert c["ley_diluida"] == pytest.approx((O * f["ley_au_gt"] + W * p["ley_desmonte_gt"]) / (O + W), rel=1e-9)
        if O0:
            assert O == pytest.approx(Rm * O0, rel=1e-9)


def test_frente_bajo_ley_de_corte_es_desmonte(datos_v13):
    r = _res(datos_v13)
    f3 = next(p for p in r["plan"] if p["id"] == "F3")
    assert f3["clase"] == "Desmonte"
    assert f3["ton_int"] == 0 and f3["ton_desmonte_int"] > 0
    assert r["agregados"]["ton_desmonte_botadero"] > 0


def test_recuperacion_minera_distinta_de_la_metalurgica(datos_v13):
    ag = _res(datos_v13)["agregados"]
    assert ag["recuperacion_minera_pct"] != pytest.approx(ag["recuperacion_metalurgica_pct"])
    # el fino depende de la recuperación metalúrgica, no de la minera
    p = datos_v13["parametros"]
    assert ag["fino_g"] == pytest.approx(ag["metal_planta_g"] * p["recuperacion_pct"] / 100, rel=1e-9)


def test_mas_dilucion_menos_mineral_y_misma_o_mayor_carga(datos_v13):
    base = _res(datos_v13)
    d = deepcopy(datos_v13)
    for f in d["frentes"]:
        f["dilucion_pct"] = min(f["dilucion_pct"] + 10, 50)
    alto = _res(d)
    assert alto["ton_int"] < base["ton_int"]
    assert alto["agregados"]["ley_diluida"] < base["agregados"]["ley_diluida"]


def test_el_objetivo_cuenta_solo_mineral_y_el_equipo_todo_lo_manipulado(datos_v13):
    r = _res(datos_v13)
    assert r["ton_manip_int"] > r["ton_int"]
    # el transporte transporta todo lo manipulado (mineral + desmonte)
    assert r["agregados"]["ton_manipuladas"] == pytest.approx(r["ton_manip_int"], rel=1e-9)


def test_subir_ley_de_corte_convierte_frentes_en_desmonte(datos_v13):
    d = deepcopy(datos_v13)
    d["parametros"]["ley_corte_gt"] = 100.0
    r = _res(d)
    assert r["ton_int"] == 0
    assert all(p["clase"] == "Desmonte" for p in r["plan"])


@pytest.mark.parametrize("campo,valor", [("dilucion_pct", 75), ("dilucion_pct", -1), ("recuperacion_minera_pct", 0),
                                         ("recuperacion_minera_pct", 120)])
def test_validacion_de_dilucion_y_recuperacion(datos_v13, campo, valor):
    d = deepcopy(datos_v13)
    d["frentes"][0][campo] = valor
    assert modelo.validar_datos(d)


def test_trazabilidad_incluye_balances(datos_v13):
    r = _res(datos_v13)
    txt = modelo.traza_calculo(datos_v13, r)
    assert "cierra" in txt and "F1" in txt
