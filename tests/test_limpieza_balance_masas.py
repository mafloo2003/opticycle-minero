"""Limpieza con scooptram: material remanente, balance de masas, recursos compartidos, sin doble contabilización."""
import pytest

import modelo
from datos_mina import ETAPAS


@pytest.mark.parametrize("pct", [0.0, 5.0, 12.0, 30.0, 60.0])
def test_balance_de_masas_por_frente(datos, pct):
    datos["parametros"]["pct_limpieza_final"] = pct
    for f in modelo.coeficientes(datos)["frentes"]:
        assert f["ton_carg"] + f["ton_limp"] == pytest.approx(f["ton"], rel=1e-12)
        assert f["ton_limp"] == pytest.approx(f["ton"] * pct / 100)


def test_sin_remanente_no_hay_horas_de_limpieza(datos):
    datos["parametros"]["pct_limpieza_final"] = 0.0
    cuch, ll = datos["equipos"]["carguio"]["rend"], datos["parametros"]["llenado_cuchara"]
    for f in modelo.coeficientes(datos)["frentes"]:
        assert f["h_limp"] == 0
        assert f["h_carg"] == pytest.approx(f["ton"] / (cuch * ll) * f["ciclo_scoop_min"] / 60)


def test_horas_de_scoop_formula_explicita(datos):
    p, cuch = datos["parametros"], datos["equipos"]["carguio"]["rend"]
    r = p["pct_limpieza_final"] / 100
    f = modelo.coeficientes(datos)["frentes"][0]
    ciclo = (p["t_fijo_scoop_min"] + 150 / (p["vel_scoop_cargado_kmh"] * 1000 / 60) + 150 / (p["vel_scoop_vacio_kmh"] * 1000 / 60))
    assert f["ciclo_scoop_min"] == pytest.approx(ciclo)
    assert f["h_carg"] == pytest.approx((1 - r) * f["ton"] / (cuch * p["llenado_cuchara"]) * ciclo / 60)
    assert f["h_limp"] == pytest.approx(r * f["ton"] / (cuch * p["llenado_cuchara_limpieza"]) * ciclo / 60)


def test_recurso_compartido_sin_doble_contabilizacion(datos):
    co = modelo.coeficientes(datos)
    assert co["scoop_limpia"] and co["cap_h"]["limpieza"] == co["cap_h"]["carguio"]
    for f in co["frentes"]:
        assert f["h"]["carguio"] == pytest.approx(f["h_carg"] + f["h_limp"])      # pool de horas-scoop
        assert f["h"]["limpieza"] == pytest.approx(f["h_limp"])                   # fila informativa (parte del pool)
    r = modelo.resolver(datos)
    sc = r["scoops"]
    carg = next(x for x in r["restricciones"] if x["nombre"] == "Carguío")
    assert sc["h_total"] == pytest.approx(sc["h_carguio"] + sc["h_limpieza"])
    assert carg["uso_int"] == pytest.approx(sc["h_total"], rel=1e-9)               # la restricción suma ambas
    assert sc["uso_pct"] == pytest.approx(sc["h_total"] / sc["capacidad_h"] * 100)


def test_balance_de_masas_del_plan_y_transporte_una_sola_vez(datos):
    r = modelo.resolver(datos)
    sc = r["scoops"]
    assert sc["ton_carguio"] + sc["ton_limpieza"] == pytest.approx(sc["ton_transportadas"], rel=1e-12)
    assert sc["ton_transportadas"] == pytest.approx(r["ton_int"], rel=1e-12)
    # el transporte mueve T_f una sola vez por disparo (no T_f + remanente)
    f = modelo.coeficientes(datos)["frentes"][1]
    assert f["viajes"] == pytest.approx(f["ton"] / (datos["equipos"]["transporte"]["rend"] * datos["parametros"]["factor_llenado"]))


def test_con_cuadrilla_las_horas_no_van_al_pool_del_scoop(datos):
    datos["parametros"]["limpieza_con_scoop"] = 0
    co = modelo.coeficientes(datos)
    assert not co["scoop_limpia"] and co["cap_h"]["limpieza"] != co["cap_h"]["carguio"]
    for f in co["frentes"]:
        assert f["h"]["carguio"] == pytest.approx(f["h_carg"])
        assert f["h_limp"] == pytest.approx(0.12 * f["vol"] / datos["equipos"]["limpieza"]["rend"])
    sc = modelo.resolver(datos)["scoops"]
    assert sc["h_limpieza"] == 0 and sc["h_limpieza_cuadrilla"] > 0
    assert sc["h_total"] == pytest.approx(sc["h_carguio"])


def test_mas_remanente_aumenta_horas_de_scoop(datos):
    horas = []
    for pct in (0, 10, 20, 40):
        datos["parametros"]["pct_limpieza_final"] = pct
        horas.append(sum(f["h"]["carguio"] for f in modelo.coeficientes(datos)["frentes"]))
    assert horas == sorted(horas) and horas[0] < horas[-1]


def test_mas_scoops_no_empeora_y_el_uso_baja_proporcionalmente(datos):
    datos["equipos"]["perforacion"]["n"] = 4                  # la perforación deja de limitar
    prev, usos = 0, []
    for n in (1, 2, 3):
        datos["equipos"]["carguio"]["n"] = n
        r = modelo.resolver(datos)
        assert r["ton_int"] >= prev - 1e-9
        prev = r["ton_int"]
        usos.append(r["scoops"]["uso_pct"])
    assert usos[0] == pytest.approx(2 * usos[1], rel=1e-9) == pytest.approx(3 * usos[2], rel=1e-9)


def test_scoop_chico_satura_y_limita_la_produccion(datos):
    """Con cuchara de 2 t y un solo scoop, el pool de horas-scoop es la restricción activa."""
    datos["equipos"]["perforacion"]["n"] = 4
    datos["equipos"]["carguio"].update(n=1, rend=2.0)
    r = modelo.resolver(datos)
    assert r["cuello"] == "Carguío" and r["scoops"]["uso_pct"] > 97
    assert "Carguío" in r["activas_lp"]
    datos["equipos"]["carguio"]["n"] = 2
    assert modelo.resolver(datos)["ton_int"] > r["ton_int"]


def test_escenario_mas_scoop_aumenta_capacidad_de_flota(datos):
    d = modelo.aplicar_ajustes(datos, {"nombre": "s", "dN": {"carguio": 1}})
    assert modelo.coeficientes(d)["cap_h"]["carguio"] == pytest.approx(1.5 * modelo.coeficientes(datos)["cap_h"]["carguio"])
