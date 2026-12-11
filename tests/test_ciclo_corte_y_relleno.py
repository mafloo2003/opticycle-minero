"""Ciclo de corte y relleno: ocupación del frente, secuencia por tipo de labor y alcance del modelo."""
import pytest

import modelo
from datos_mina import ALCANCE_MODELO, TIPO_CYR, TIPO_DESARROLLO


def _coef(d, fid):
    return next(f for f in modelo.coeficientes(d)["frentes"] if f["id"] == fid)


def test_cyr_incluye_relleno_habilitacion_y_espera(datos):
    p = datos["parametros"]
    H = p["guardias_dia"] * p["horas_efectivas_guardia"]
    f = _coef(datos, "F1")                                   # corte y relleno
    assert f["tipo_labor"] == TIPO_CYR
    esperado = (f["h"]["perforacion"] + f["h"]["voladura"] + p["t_ventilacion_h"] + p["t_desatado_h"]
                + f["h_carg"] + f["h_limp"] + p["t_improductivo_h"] + f["h"]["relleno"] + p["t_habilitacion_h"])
    assert f["t_trab"] == pytest.approx(esperado)
    assert f["t_espera"] == p["t_curado_relleno_h"]
    assert f["t_ocup"] == pytest.approx(esperado + p["t_curado_relleno_h"] * H / 24)
    assert f["secuencial"]["relleno (colocación)"] == pytest.approx(f["h"]["relleno"])


def test_desarrollo_no_tiene_relleno_habilitacion_ni_curado(datos):
    f = _coef(datos, "F3")
    assert f["tipo_labor"] == TIPO_DESARROLLO
    assert f["t_espera"] == 0
    assert f["secuencial"]["relleno (colocación)"] == 0
    assert f["secuencial"]["habilitación del siguiente corte (técnico)"] == 0
    assert f["h"]["relleno"] > 0                              # la planta igualmente consume horas (relleno diferido)


def test_misma_labor_como_cyr_ocupa_mas_que_como_desarrollo(datos):
    f_des = _coef(datos, "F3")["t_ocup"]
    datos["frentes"][2]["tipo_labor"] = TIPO_CYR
    assert _coef(datos, "F3")["t_ocup"] > f_des


def test_el_transporte_va_en_paralelo_y_no_ocupa_el_frente(datos):
    antes = _coef(datos, "F2")
    datos["equipos"]["transporte"]["n"] = 5
    datos["frentes"][1]["distancia_m"] = 2000
    datos["parametros"]["t_fijo_transporte_min"] = 30
    despues = _coef(datos, "F2")
    assert despues["h"]["transporte"] > antes["h"]["transporte"]      # más horas-camión...
    assert despues["t_ocup"] == pytest.approx(antes["t_ocup"])        # ...pero el frente no se ocupa más


def test_curado_ocupa_calendario_no_horas_equipo(datos):
    antes = modelo.coeficientes(datos)
    datos["parametros"]["t_curado_relleno_h"] = 24
    despues = modelo.coeficientes(datos)
    assert despues["cap_h"] == antes["cap_h"]
    for fa, fd in zip(antes["frentes"], despues["frentes"]):
        assert fd["h"] == fa["h"]                                      # no cambia ninguna hora-equipo
        if fa["tipo_labor"] == TIPO_CYR:
            assert fd["t_ocup"] > fa["t_ocup"]
        else:
            assert fd["t_ocup"] == pytest.approx(fa["t_ocup"])


def test_mas_curado_no_aumenta_la_produccion(datos):
    prev = None
    for horas in (0, 3, 6, 12, 24):
        datos["parametros"]["t_curado_relleno_h"] = horas
        v = modelo.resolver(datos)["ton_lp"]
        assert prev is None or v <= prev + 1e-9
        prev = v


def test_ocupacion_es_restriccion_del_modelo(datos):
    r = modelo.resolver(datos)
    filas = [x for x in r["restricciones"] if x["tipo"] == "frente"]
    assert len(filas) == len(datos["frentes"])
    for x, p in zip(filas, r["plan"]):
        assert x["uso_int"] == pytest.approx(p["t_ocup"] * p["d_int"], rel=1e-9)
        assert x["uso_int"] <= x["capacidad"] + 1e-6


def test_alcance_agregado_mensual_identificado(datos):
    assert "PLANIFICACIÓN AGREGADA MENSUAL" in ALCANCE_MODELO
    assert modelo.resolver(datos)["alcance"] == ALCANCE_MODELO
    assert "AGREGADA MENSUAL" in modelo.TEXTO_MODELO
    assert "AGREGADA MENSUAL" in "\n".join(modelo.analizar(datos)["recomendaciones"])
