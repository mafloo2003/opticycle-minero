"""V1.3 - desarrollo y preparación, modelo económico, mínimos técnicos y limitantes conjuntas."""
from copy import deepcopy

import pytest

import modelo
from datos_mina import datos_ejemplo


# ------------------------------------------------------------------ desarrollo
def test_avance_minimo_se_cumple(datos_v13):
    r = modelo.resolver(datos_v13)
    for p in r["plan"]:
        assert p["d_mes"] >= p["lb_mes"]
        if p["avance_min_m_mes"] > 0:
            assert p["cumple_avance"] and p["avance_m_mes"] >= p["avance_min_m_mes"] - 1e-9


def test_avance_minimo_fuerza_disparos_aunque_cueste_objetivo(datos_v13):
    d = deepcopy(datos_v13)
    f3 = d["frentes"][2]
    f3["avance_min_m_mes"] = 90.0
    r = modelo.resolver(d)
    r0 = modelo.resolver(datos_v13)
    assert next(p for p in r["plan"] if p["id"] == "F3")["d_mes"] > next(p for p in r0["plan"] if p["id"] == "F3")["d_mes"]
    assert r["ton_int"] <= r0["ton_int"] + 1e-9


def test_reserva_y_limite_de_explotacion_acotan_disparos(datos_v13):
    d = deepcopy(datos_v13)
    d["frentes"][0]["reserva_mineral_t"] = 3000.0
    d["frentes"][0]["limite_explotacion_pct"] = 50.0
    r = modelo.resolver(d)
    p = next(x for x in r["plan"] if x["id"] == "F1")
    assert p["reserva_usada_t"] <= 3000.0 * 0.5 + 1e-6
    assert p["d_mes"] <= p["ub_mes"]


def test_meta_imposible_es_diagnosticada(datos_v13):
    d = deepcopy(datos_v13)
    d["frentes"][2]["avance_min_m_mes"] = 1e6
    with pytest.raises(modelo.ErrorFactibilidad) as e:
        modelo.resolver(d)
    assert "F3" in str(e.value)
    diag = modelo.diagnosticar_factibilidad(d)
    assert not diag["factible"] and diag["problemas"]
    assert issubclass(modelo.ErrorFactibilidad, modelo.ErrorSolucion)


def test_meta_factible_se_declara_factible(datos_v13):
    assert modelo.diagnosticar_factibilidad(datos_v13)["factible"]


def test_meta_incompatible_con_reserva(datos_v13):
    d = deepcopy(datos_v13)
    d["frentes"][4]["avance_min_m_mes"] = 24.0
    d["frentes"][4]["reserva_mineral_t"] = 100.0       # reserva mínima: no alcanza para el avance
    with pytest.raises(modelo.ErrorFactibilidad):
        modelo.resolver(d)


# ------------------------------------------------------------------ economía
def test_costos_desglosados_suman_el_total(datos_v13):
    ag = modelo.resolver(datos_v13)["agregados"]
    assert sum(ag["costos_variables"].values()) == pytest.approx(ag["costo_variable"], rel=1e-9)
    assert ag["costo_total"] == pytest.approx(ag["costo_variable"] + ag["costo_fijo_equipos"] + ag["costo_fijo_mina"], rel=1e-9)
    assert ag["margen_neto"] == pytest.approx(ag["ingreso"] - ag["costo_total"], rel=1e-9)
    assert ag["contribucion"] == pytest.approx(ag["ingreso"] - ag["costo_variable"], rel=1e-9)


def test_costo_fijo_de_equipos_es_por_unidad_y_mes(datos_v13):
    d = datos_v13
    esperado = sum(e["n"] * e["costo_mes_usd"] for e in d["equipos"].values()) / d["parametros"]["dias_mes"]
    assert modelo.resolver(d)["agregados"]["costo_fijo_equipos"] == pytest.approx(esperado, rel=1e-9)


def test_sin_doble_conteo_el_costo_general_solo_cubre_lo_no_desglosado(datos_v13):
    d0 = deepcopy(datos_v13)
    d0["parametros"]["costo_operativo_usd_t"] = 0.0
    a0 = modelo.resolver(d0)["agregados"]
    d1 = deepcopy(datos_v13)
    d1["parametros"]["costo_operativo_usd_t"] = 10.0
    a1 = modelo.resolver(d1)["agregados"]
    # el aumento de costo es exactamente 10 S/t sobre lo manipulado; las demás líneas no cambian
    assert a1["costo_variable"] - a0["costo_variable"] == pytest.approx(10.0 * a1["ton_manipuladas"], rel=1e-6)
    for k, v in a0["costos_variables"].items():
        if k != "general":
            assert a1["costos_variables"][k] == pytest.approx(v, rel=1e-9)


def test_ampliaciones_miden_produccion_costo_y_margen_incremental(datos_v13):
    r = modelo.analizar(datos_v13)
    for f in r["ampliaciones"]["filas"]:
        if not f["valida"]:
            continue
        assert f["costo_adicional"] == pytest.approx(f["delta_costo_variable"] + f["delta_costo_equipos"], rel=1e-9)
        assert f["margen_incremental"] == pytest.approx(f["delta_ingreso"] - f["costo_adicional"], rel=1e-9)
        assert f["delta_costo_equipos"] > 0           # agregar una unidad cuesta, aunque no produzca más


def test_ampliacion_con_cuello_de_equipo_produce_mas(datos_v13):
    d = deepcopy(datos_v13)
    d["parametros"]["costo_fijo_mina_mes_usd"] = 0.0
    d["equipos"]["perforacion"]["n"] = 1
    d["equipos"]["perforacion"]["costo_mes_usd"] = 1000.0
    r = modelo.analizar(d)
    fila = next(f for f in r["ampliaciones"]["filas"] if f["valida"] and "Perforación" in f["nombre"])
    assert fila["delta_mineral"] > 0


# ------------------------------------------------------------------ mínimos técnicos y estado
def test_tiempo_bajo_el_minimo_tecnico_se_rechaza(datos_v13):
    d = deepcopy(datos_v13)
    d["parametros"]["t_ventilacion_h"] = 0.1
    errs = modelo.validar_datos(d)
    assert any("mínimo técnico" in e for e in errs)
    with pytest.raises(modelo.ErrorDeValidacion):
        modelo.exigir_datos_validos(d)


def test_minimo_cero_avisa_proteccion_desactivada(datos_equivalente=None):
    from datos_mina import datos_equivalente_v1_2
    d = datos_equivalente_v1_2()
    assert modelo.validar_datos(d) == []
    assert any("PROTECCIÓN DESACTIVADA" in a for a in modelo.advertencias_datos(d))


def test_minimos_por_defecto_no_generan_aviso_de_proteccion(datos_v13):
    assert not any("PROTECCIÓN DESACTIVADA" in a for a in modelo.advertencias_datos(datos_v13))


def test_validado_exige_fuente(datos_v13):
    d = deepcopy(datos_v13)
    d["estado_parametros"]["precio_oro_usd_oz"] = {"estado": "Validado", "fuente": ""}
    assert any("fuente" in e for e in modelo.validar_datos(d))
    d["estado_parametros"]["precio_oro_usd_oz"] = {"estado": "Validado", "fuente": "Cotización LBMA, 2026-12"}
    assert modelo.validar_datos(d) == []


def test_aviso_de_parametros_ficticios(datos_v13):
    assert any("FICTICIOS" in a for a in modelo.advertencias_datos(datos_v13))


def test_escenarios_no_pueden_reducir_tiempos_de_seguridad(datos_v13):
    esc = dict(modelo.ESCENARIOS_BASE[0], t_obligatorio_mult=0.5)
    assert modelo.validar_escenario(esc)
    with pytest.raises(modelo.ErrorDeValidacion):
        modelo.aplicar_ajustes(datos_v13, esc)
    ok = modelo.aplicar_ajustes(datos_v13, dict(modelo.ESCENARIOS_BASE[0], t_obligatorio_mult=1.5))
    assert ok["parametros"]["t_ventilacion_h"] == pytest.approx(datos_v13["parametros"]["t_ventilacion_h"] * 1.5)


# ------------------------------------------------------------------ limitantes conjuntas
def test_limitantes_evalua_todas_las_familias(datos_v13):
    lim = modelo.analizar(datos_v13)["limitantes"]
    tipos = {f["tipo"] for f in lim["filas"]}
    assert {"Equipos (etapa)", "Ocupación de frente", "Límite de disparos", "Reserva / límite de explotación"} <= tipos


def test_limitante_principal_no_es_simplemente_la_mayor_utilizacion(datos_v13):
    r = modelo.analizar(datos_v13)
    lim = r["limitantes"]
    mayor_uso = max(lim["filas"], key=lambda f: f["uso_pct"])
    # la principal es la de mayor ganancia al relajarla
    assert lim["principal"]["ganancia"] == max(f["ganancia"] for f in lim["filas"])
    assert lim["principal"]["ganancia"] >= mayor_uso["ganancia"]
    # en el ejemplo el equipo tiene holgura: el límite lo ponen frentes, disparos y reservas
    assert lim["principal"]["tipo"] != "Equipos (etapa)"


def test_relajar_una_restriccion_no_empeora_el_objetivo(datos_v13):
    assert all(f["ganancia"] >= -1e-7 for f in modelo.analizar(datos_v13)["limitantes"]["filas"])


def test_obligaciones_de_avance_se_informan(datos_v13):
    obl = modelo.analizar(datos_v13)["limitantes"]["obligaciones"]
    assert {o["nombre"] for o in obl} >= {"Avance mínimo F3", "Avance mínimo F5"}
