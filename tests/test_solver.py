"""Solucionador: estado, factibilidad, cota, brecha y verificación posterior de la solución entera."""
from types import SimpleNamespace

import numpy as np
import pytest

import modelo


def _matriz(datos):
    """Reconstruye A, b y cotas de forma independiente a partir de los coeficientes."""
    co = modelo.coeficientes(datos)
    dias = datos["parametros"]["dias_mes"]
    A = [[f["h"][e] for f in co["frentes"]] for e in modelo.ETAPAS]
    b = [co["cap_h"][e] * dias for e in modelo.ETAPAS]
    for k, f in enumerate(co["frentes"]):
        fila = [0.0] * len(co["frentes"]); fila[k] = f["t_ocup"]
        A.append(fila); b.append(co["H"] * dias)
    ub = [f["disparos_max"] * dias for f in co["frentes"]]
    return np.array(A), np.array(b), np.array(ub)


def test_estado_optimo_con_cota_y_brecha(datos):
    s = modelo.resolver(datos)["solver"]
    assert s["optima"] and s["factible"] and s["verificada"] and s["codigo"] == 0
    assert "ÓPTIMO" in s["estado"]
    assert s["cota"] >= s["valor"] - 1e-9
    assert s["brecha_rel"] <= 1e-6 and s["brecha_abs"] >= 0
    assert s["cota_relajacion"] >= s["valor"] - 1e-9
    assert s["max_violacion"] <= 1e-6


@pytest.mark.parametrize("objetivo", ["toneladas", "margen"])
def test_solucion_entera_cumple_todas_las_restricciones(datos, objetivo):
    r = modelo.resolver(datos, objetivo)
    A, b, ub = _matriz(datos)
    x = np.array([p["d_mes"] for p in r["plan"]], float)
    assert np.all(x == np.round(x)) and np.all(x >= 0) and np.all(x <= ub + 1e-9)
    assert np.all(A @ x <= b * (1 + 1e-9) + 1e-9)
    assert modelo.verificar_solucion(A, b, ub, x)[0]


def test_la_relajacion_continua_es_cota_superior(datos):
    for obj in ("toneladas", "margen"):
        r = modelo.resolver(datos, obj)
        assert r["obj_lp"] >= r["obj_int"] - 1e-9


def test_verificar_solucion_detecta_violaciones(datos):
    A, b, ub = _matriz(datos)
    assert not modelo.verificar_solucion(A, b, ub, ub + 1)[0]               # excede cotas y capacidades
    assert not modelo.verificar_solucion(A, b, ub, -np.ones(len(ub)))[0]    # negativa
    assert not modelo.verificar_solucion(A, b, ub, np.full(len(ub), 0.5))[0]  # no entera


def _falso_milp(x, status, mensaje="", dual=None):
    def f(*a, **k):
        return SimpleNamespace(x=None if x is None else np.array(x, float), status=status, message=mensaje,
                               success=status == 0, mip_dual_bound=dual, mip_node_count=1)
    return f


def test_solucion_no_probada_optima_no_se_presenta_como_optima(datos, monkeypatch):
    base = modelo.resolver(datos)
    x = [p["d_mes"] // 2 for p in base["plan"]]                  # factible pero claramente subóptima
    monkeypatch.setattr(modelo, "milp", _falso_milp(x, 1, "Time limit reached"))
    r = modelo.resolver(datos)
    s = r["solver"]
    assert not s["optima"] and s["factible"] and s["verificada"]
    assert "NO probada óptima" in s["estado"] and "ÓPTIMO" not in s["estado"].replace("NO probada óptima", "")
    assert s["brecha_rel"] > 0.1                                  # brecha informada, grande
    assert r["ton_int"] < base["ton_int"]
    texto = "\n".join(modelo.recomendaciones(datos, r, {e: None for e in modelo.ETAPAS}))
    assert "ADVERTENCIA DEL SOLUCIONADOR" in texto


def test_sin_solucion_entera_no_se_fabrica_una_por_redondeo(datos, monkeypatch):
    monkeypatch.setattr(modelo, "milp", _falso_milp(None, 2, "Infeasible"))
    with pytest.raises(modelo.ErrorSolucion):
        modelo.resolver(datos)


def test_solucion_que_viola_restricciones_se_rechaza(datos, monkeypatch):
    A, b, ub = _matriz(datos)
    monkeypatch.setattr(modelo, "milp", _falso_milp(ub, 0, "Optimal"))   # todo al máximo: viola capacidades
    with pytest.raises(modelo.ErrorSolucion) as e:
        modelo.resolver(datos)
    assert "NO cumple" in str(e.value)


def test_solucion_no_entera_se_rechaza(datos, monkeypatch):
    n = len(datos["frentes"])
    monkeypatch.setattr(modelo, "milp", _falso_milp([0.5] * n, 0, "Optimal"))
    with pytest.raises(modelo.ErrorSolucion):
        modelo.resolver(datos)


def test_precios_sombra_solo_en_restricciones_activas_de_la_relajacion(datos):
    r = modelo.resolver(datos)
    for x in r["restricciones"]:
        assert x["dual"] >= 0
        if x["dual"] > 1e-9:
            assert x["activa_lp"]
    assert r["activas_lp"] and set(r["activas_lp"]) != set(r["activas_int"])      # LP != entero en este caso


def test_activas_lp_y_entero_se_reportan_por_separado(datos):
    r = modelo.analizar(datos)
    texto = "\n".join(r["recomendaciones"])
    assert "ACTIVAS EN LA RELAJACIÓN CONTINUA" in texto and "ACTIVAS EN EL MODELO ENTERO" in texto
    for x in r["restricciones"]:
        assert x["activa_int"] == (x["capacidad"] > 0 and x["uso_int"] >= x["capacidad"] * (1 - modelo.TOL_REL))
