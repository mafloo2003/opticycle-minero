"""Consistencia: resultados obsoletos (datos u objetivo modificados) no se pueden exportar."""
import pytest

import excel_io
import modelo


def test_huella_estable_y_sensible(datos, copia):
    h = modelo.huella_datos(datos, "toneladas")
    assert h == modelo.huella_datos(copia(datos), "toneladas")
    assert h != modelo.huella_datos(datos, "margen")
    d2 = copia(datos); d2["equipos"]["perforacion"]["n"] = 3
    assert h != modelo.huella_datos(d2, "toneladas")
    d3 = copia(datos); d3["parametros"]["t_ventilacion_h"] += 0.001
    assert h != modelo.huella_datos(d3, "toneladas")


def test_los_resultados_llevan_su_huella(datos):
    r = modelo.resolver(datos, "margen")
    assert r["huella"] == modelo.huella_datos(datos, "margen")


@pytest.mark.parametrize("cambio", ["equipos", "parametro", "frente", "objetivo"])
def test_exportar_resultados_obsoletos_se_rechaza(datos, tmp_path, cambio):
    r = modelo.analizar(datos, "toneladas")
    if cambio == "equipos":
        datos["equipos"]["perforacion"]["n"] = 3
    elif cambio == "parametro":
        datos["parametros"]["dias_mes"] = 25
    elif cambio == "frente":
        datos["frentes"][0]["ley_au_gt"] += 1
    else:
        r = modelo.analizar(datos, "margen"); r["objetivo"] = "toneladas"          # objetivo distinto al resuelto
    with pytest.raises(modelo.ResultadoObsoleto):
        excel_io.exportar_resultados(tmp_path / "x.xlsx", datos, r)
    assert not (tmp_path / "x.xlsx").exists()


def test_exportar_escenarios_obsoletos_se_rechaza(datos, tmp_path, copia):
    r = modelo.analizar(datos)
    esc = modelo.ejecutar_escenarios(copia(datos) | {"parametros": {**datos["parametros"], "dias_mes": 24}}, modelo.ESCENARIOS_BASE)
    with pytest.raises(modelo.ResultadoObsoleto):
        excel_io.exportar_resultados(tmp_path / "x.xlsx", datos, r, esc)


def test_escenarios_llevan_la_huella_del_objetivo(datos):
    esc = modelo.ejecutar_escenarios(datos, modelo.ESCENARIOS_BASE[:2], "margen")
    assert all(e["huella_base"] == modelo.huella_datos(datos, "margen") for e in esc)
