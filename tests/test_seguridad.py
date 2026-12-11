"""Seguridad minera: los tiempos de seguridad y técnicos no se reducen; las recomendaciones no lo sugieren."""
import re

import pytest

import modelo
from datos_mina import (CAT_IMPRODUCTIVO, CAT_SEGURIDAD, CAT_TECNICO, PARAM_META, PARAMS_IMPRODUCTIVOS,
                        PARAMS_SEGURIDAD_Y_TECNICOS)

OBLIGATORIOS = ["t_ventilacion_h", "t_desatado_h", "t_curado_relleno_h", "t_habilitacion_h"]
# verbos de reducción cerca de un tiempo de seguridad dentro de la misma oración
PATRON_PELIGROSO = re.compile(
    r"(reduc|acort|dismin|recort|elimin|apresur|omit|saltar)\w*[^.]*(ventilaci|reingreso|desatad|estabiliz|curad|habilitaci)"
    r"|(ventilaci|reingreso|desatad|estabiliz|curad|habilitaci)\w*[^.]*(reduc|acort|dismin|recort|elimin|apresur|omit)",
    re.IGNORECASE)


def test_clasificacion_de_tiempos_en_los_parametros():
    cats = {c: cat for c, cat, *_ in PARAM_META}
    assert all(cats[c] in (CAT_SEGURIDAD, CAT_TECNICO) for c in OBLIGATORIOS)
    assert all(cats[c] == CAT_IMPRODUCTIVO for c in PARAMS_IMPRODUCTIVOS)
    assert set(PARAMS_SEGURIDAD_Y_TECNICOS) == set(OBLIGATORIOS)
    assert not set(OBLIGATORIOS) & set(PARAMS_IMPRODUCTIVOS)


def test_mejora_de_improductivos_no_toca_seguridad(datos):
    d = modelo.aplicar_ajustes(datos, {"nombre": "m", "t_improd_mult": 0.5})
    for c in OBLIGATORIOS:
        assert d["parametros"][c] == datos["parametros"][c]
    for c in PARAMS_IMPRODUCTIVOS:
        assert d["parametros"][c] == pytest.approx(0.5 * datos["parametros"][c])


def test_ningun_escenario_reduce_tiempos_obligatorios(datos):
    for esc in modelo.ESCENARIOS_BASE:
        d = modelo.aplicar_ajustes(datos, esc)
        for c in OBLIGATORIOS:
            assert d["parametros"][c] >= datos["parametros"][c], (esc["nombre"], c)


def test_los_tiempos_obligatorios_solo_pueden_aumentar(datos):
    d = modelo.aplicar_ajustes(datos, {"nombre": "p", "t_obligatorio_mult": 1.25})
    for c in OBLIGATORIOS:
        assert d["parametros"][c] == pytest.approx(1.25 * datos["parametros"][c])
    with pytest.raises(modelo.ErrorDeValidacion):
        modelo.aplicar_ajustes(datos, {"nombre": "p", "t_obligatorio_mult": 0.99})


def test_mas_seguridad_nunca_aumenta_la_produccion(datos):
    base = modelo.resolver(datos)["ton_lp"]
    for m in (1.1, 1.5, 2.0):
        r = modelo.resolver(modelo.aplicar_ajustes(datos, {"nombre": "p", "t_obligatorio_mult": m}))
        assert r["ton_lp"] <= base + 1e-9


@pytest.mark.parametrize("objetivo", ["toneladas", "margen"])
@pytest.mark.parametrize("variante", ["base", "mas_jumbos", "mas_todo", "sin_scoop_limpia", "curado_largo"])
def test_recomendaciones_no_sugieren_reducir_seguridad(datos, objetivo, variante):
    if variante == "mas_jumbos":
        datos["equipos"]["perforacion"]["n"] = 4
    elif variante == "mas_todo":
        for e in datos["equipos"].values():
            e["n"] += 2
    elif variante == "sin_scoop_limpia":
        datos["parametros"]["limpieza_con_scoop"] = 0
    elif variante == "curado_largo":
        datos["parametros"]["t_curado_relleno_h"] = 24
    res = modelo.analizar(datos, objetivo)
    for linea in res["recomendaciones"]:
        for oracion in re.split(r"(?<=[.;])\s+", linea):
            assert not PATRON_PELIGROSO.search(oracion), f"Recomendación insegura: {oracion}"


def test_nombre_mejor_ampliacion_productiva(datos):
    res = modelo.analizar(datos, "toneladas")
    texto = "\n".join(res["recomendaciones"])
    assert "MEJOR AMPLIACIÓN PRODUCTIVA" in texto
    assert "MEJOR INVERSIÓN" not in texto
    assert "no incluye costos" in texto.lower()


def test_el_texto_declara_tiempos_fijos(datos):
    datos["equipos"]["perforacion"]["n"] = 3          # fuerza ocupación de frentes como limitante
    texto = "\n".join(modelo.analizar(datos)["recomendaciones"])
    if "ocupación limita" in texto:
        assert "se mantienen fijos" in texto
