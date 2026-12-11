"""Regresión: V1.0 y V1.1 congeladas reproducen sus cifras; V1.2 es equivalente a V1.1 en modo compatibilidad."""
import pytest

import modelo
from legacy import modelo_v1_0 as m0
from legacy import modelo_v1_1 as m1
from legacy.datos_v1_0 import datos_ejemplo as datos_v1_0
from legacy.datos_v1_1 import datos_ejemplo as datos_v1_1


# ----------------------------------------------------------------- V1.0 (primera entrega)
def test_v1_0_cifras_de_referencia():
    d = datos_v1_0()
    r = m0.analizar(d, "toneladas")
    assert r["ton_int"] == pytest.approx(772.5475, abs=1e-3)
    assert r["ton_lp"] == pytest.approx(773.3841, abs=1e-3)
    assert r["margen_int"] == pytest.approx(196974.09, abs=0.01)
    assert r["disparos_mes"] == 163 and r["cuello"] == "Perforación"
    assert m0.resolver(m0.aplicar_ajustes(d, {"dN": {"perforacion": 1}}))["ton_int"] == pytest.approx(989.5218, abs=1e-3)
    assert m0.resolver(d, "margen")["margen_int"] == pytest.approx(211544.64, abs=0.01)


def test_v1_0_escenarios():
    esc = m0.ejecutar_escenarios(datos_v1_0(), m0.ESCENARIOS_BASE)
    assert [round(e["ton_int"], 1) for e in esc] == [772.5, 989.5, 989.5, 814.1, 849.8, 773.5, 1061.9, 657.6]


# ----------------------------------------------------------------- V1.1 (auditada con ChatGPT)
def test_v1_1_cifras_de_la_auditoria():
    d = datos_v1_1()
    r = m1.analizar(d, "toneladas")
    assert r["ton_int"] == pytest.approx(777.9348, abs=1e-4)
    assert r["ton_lp"] == pytest.approx(779.01555, abs=1e-4)
    assert r["disparos_mes"] == 162
    assert r["cuello"] == "Perforación"
    assert m1.resolver(m1.aplicar_ajustes(d, {"dN": {"perforacion": 1}}))["ton_int"] == pytest.approx(1078.40264, abs=1e-4)
    assert m1.resolver(d, "margen")["margen_int"] == pytest.approx(227071.20, abs=0.01)


def test_v1_1_escenarios():
    esc = m1.ejecutar_escenarios(datos_v1_1(), m1.ESCENARIOS_BASE)
    assert [round(e["ton_int"], 1) for e in esc] == [777.9, 1078.4, 777.9, 1078.4, 819.5, 854.7, 779.8, 1127.0, 662.3]


def test_v1_1_defecto_t_mult_negativo_documentado():
    """V1.1 aceptaba t_mult = -1 (tiempos negativos). V1.2 lo rechaza (ver test_validacion)."""
    d = m1.aplicar_ajustes(datos_v1_1(), {"t_mult": -1.0})
    assert d["parametros"]["t_ventilacion_h"] < 0          # defecto de V1.1: tiempo negativo
    assert m1.resolver(d)["ton_int"] > 0                   # ... y aun así devolvía una producción


# ----------------------------------------------------------------- V1.2
def test_v1_2_equivalencia_con_v1_1_en_modo_compatibilidad(datos_compat):
    """Con remanente 0, sin curado/habilitación/improductivos y todo 'Desarrollo', V1.2 == V1.1 (pct_limpieza = 0)."""
    v = datos_v1_1()
    v["parametros"]["pct_limpieza_final"] = 0.0
    a, b = modelo.resolver(datos_compat), m1.resolver(v)
    assert a["ton_int"] == pytest.approx(b["ton_int"], abs=1e-9)
    assert a["ton_lp"] == pytest.approx(b["ton_lp"], abs=1e-9)
    assert a["disparos_mes"] == b["disparos_mes"]
    assert [p["d_mes"] for p in a["plan"]] == [p["d_mes"] for p in b["plan"]]
    assert a["ton_int"] == pytest.approx(778.7772692308, abs=1e-6)


def test_v1_2_cifras_de_referencia(datos):
    r = modelo.analizar(datos, "toneladas")
    assert r["ton_int"] == pytest.approx(747.2853173077, abs=1e-6)
    assert r["ton_lp"] == pytest.approx(748.9265466977, abs=1e-6)
    assert r["margen_int"] == pytest.approx(165914.666541, abs=0.01)
    assert r["disparos_mes"] == 177 and [p["d_mes"] for p in r["plan"]] == [31, 27, 40, 28, 51]
    assert r["cuello"] == "Perforación"
    assert modelo.resolver(modelo.aplicar_ajustes(datos, {"nombre": "j", "dN": {"perforacion": 1}}))["ton_int"] \
        == pytest.approx(785.5631480769, abs=1e-6)
    assert modelo.resolver(datos, "margen")["margen_int"] == pytest.approx(166972.551831, abs=0.01)


def test_v1_2_escenarios_base_sin_reduccion_de_seguridad(datos):
    esc = modelo.ejecutar_escenarios(datos, modelo.ESCENARIOS_BASE)
    assert len(esc) == len(modelo.ESCENARIOS_BASE) and all(e["optima"] for e in esc)
    assert esc[0]["delta_pct"] == 0.0
    assert esc[-1]["ton_int"] < esc[0]["ton_int"]           # el pesimista empeora
