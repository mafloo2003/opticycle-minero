"""Validación centralizada: validar_datos() y validar_escenario()."""
import math

import numpy as np
import pytest

import modelo
from datos_mina import ETAPAS


def _mut(f):
    def hacer(d):
        f(d)
        return d
    return hacer


CASOS_DATOS = {
    "n_taladros negativo": lambda d: d["frentes"][0].update(n_taladros=-4),
    "n_taladros fraccionario": lambda d: d["frentes"][0].update(n_taladros=42.5),
    "ley negativa": lambda d: d["frentes"][0].update(ley_au_gt=-1),
    "distancia negativa": lambda d: d["frentes"][1].update(distancia_m=-10),
    "densidad cero": lambda d: d["frentes"][0].update(densidad_t_m3=0),
    "eficiencia mayor que 1": lambda d: d["frentes"][0].update(eficiencia_avance=1.2),
    "ratio de relleno negativo": lambda d: d["frentes"][0].update(ratio_relleno=-0.1),
    "disparos_max NaN": lambda d: d["frentes"][0].update(disparos_max=float("nan")),
    "ancho infinito": lambda d: d["frentes"][0].update(ancho_m=float("inf")),
    "tipo de labor inválido": lambda d: d["frentes"][0].update(tipo_labor="Tajeo abierto"),
    "id duplicado": lambda d: d["frentes"][1].update(id=d["frentes"][0]["id"]),
    "id vacío": lambda d: d["frentes"][0].update(id="  "),
    "sin frentes": lambda d: d.update(frentes=[]),
    "velocidad cero": lambda d: d["parametros"].update(vel_cargado_kmh=0),
    "velocidad negativa": lambda d: d["parametros"].update(vel_vacio_kmh=-5),
    "velocidad scoop no positiva": lambda d: d["parametros"].update(vel_scoop_cargado_kmh=0),
    "recuperación mayor a 100 %": lambda d: d["parametros"].update(recuperacion_pct=101),
    "recuperación cero": lambda d: d["parametros"].update(recuperacion_pct=0),
    "parámetro NaN": lambda d: d["parametros"].update(precio_oro_usd_oz=float("nan")),
    "parámetro infinito": lambda d: d["parametros"].update(costo_operativo_usd_t=float("inf")),
    "tiempo de ventilación negativo": lambda d: d["parametros"].update(t_ventilacion_h=-1),
    "jornada mayor a 24 h": lambda d: d["parametros"].update(guardias_dia=3, horas_efectivas_guardia=9),
    "guardias fraccionarias": lambda d: d["parametros"].update(guardias_dia=2.5),
    "días por mes cero": lambda d: d["parametros"].update(dias_mes=0),
    "remanente 100 %": lambda d: d["parametros"].update(pct_limpieza_final=100),
    "remanente negativo": lambda d: d["parametros"].update(pct_limpieza_final=-1),
    "limpieza_con_scoop = 2": lambda d: d["parametros"].update(limpieza_con_scoop=2),
    "llenado de cuchara > 1": lambda d: d["parametros"].update(llenado_cuchara=1.3),
    "falta un parámetro": lambda d: d["parametros"].pop("t_desatado_h"),
    "equipos fraccionarios": lambda d: d["equipos"]["perforacion"].update(n=2.5),
    "equipos negativos": lambda d: d["equipos"]["carguio"].update(n=-1),
    "DF mayor que 1": lambda d: d["equipos"]["perforacion"].update(df=1.1),
    "UT cero": lambda d: d["equipos"]["voladura"].update(ut=0),
    "rendimiento cero": lambda d: d["equipos"]["relleno"].update(rend=0),
    "rendimiento NaN": lambda d: d["equipos"]["transporte"].update(rend=float("nan")),
    "cuchara en t/h": lambda d: d["equipos"]["carguio"].update(unidad="t/h"),
    "cuchara de 60 t (60 t/h mal interpretado)": lambda d: d["equipos"]["carguio"].update(rend=60.0),
    "falta una etapa": lambda d: d["equipos"].pop("relleno"),
    "texto en campo numérico": lambda d: d["parametros"].update(dias_mes="26"),
    "booleano en campo numérico": lambda d: d["parametros"].update(dias_mes=True),
}


def test_los_datos_de_ejemplo_son_validos(datos):
    assert modelo.validar_datos(datos) == []


def test_acepta_tipos_numpy(datos):
    datos["parametros"]["dias_mes"] = np.float64(26)
    datos["equipos"]["perforacion"]["n"] = np.int64(2)
    assert modelo.validar_datos(datos) == []


@pytest.mark.parametrize("nombre", list(CASOS_DATOS))
def test_datos_invalidos_se_rechazan_en_todo_el_motor(datos, nombre):
    CASOS_DATOS[nombre](datos)
    assert modelo.validar_datos(datos), f"validar_datos no rechazó: {nombre}"
    for funcion in (modelo.coeficientes, modelo.resolver, modelo.analizar):
        with pytest.raises(modelo.ErrorDeValidacion):
            funcion(datos)
    with pytest.raises(modelo.ErrorDeValidacion):
        modelo.ejecutar_escenarios(datos, modelo.ESCENARIOS_BASE)
    with pytest.raises(modelo.ErrorDeValidacion):
        modelo.aplicar_ajustes(datos, {"nombre": "x"})


def test_se_informan_todos_los_errores_juntos(datos):
    datos["parametros"].update(vel_cargado_kmh=-1, recuperacion_pct=130)
    datos["equipos"]["perforacion"]["n"] = 1.5
    assert len(modelo.validar_datos(datos)) >= 3


CASOS_ESCENARIO = {
    "t_mult = -1 (defecto de V1.1)": dict(nombre="x", t_mult=-1),
    "t_mult = 0.8 (campo eliminado)": dict(nombre="x", t_mult=0.8),
    "t_improd_mult negativo": dict(nombre="x", t_improd_mult=-1),
    "t_improd_mult cero": dict(nombre="x", t_improd_mult=0),
    "t_improd_mult NaN": dict(nombre="x", t_improd_mult=float("nan")),
    "t_improd_mult infinito": dict(nombre="x", t_improd_mult=float("inf")),
    "t_improd_mult excesivo": dict(nombre="x", t_improd_mult=10),
    "t_obligatorio_mult < 1 (reduce seguridad)": dict(nombre="x", t_obligatorio_mult=0.9),
    "t_obligatorio_mult NaN": dict(nombre="x", t_obligatorio_mult=float("nan")),
    "rend_mult cero": dict(nombre="x", rend_mult=0),
    "rend_mult negativo": dict(nombre="x", rend_mult=-1),
    "rend_mult infinito": dict(nombre="x", rend_mult=float("inf")),
    "dN fraccionario": dict(nombre="x", dN={"perforacion": 0.5}),
    "dN con etapa desconocida": dict(nombre="x", dN={"chancado": 1}),
    "dN deja equipos negativos": dict(nombre="x", dN={"relleno": -5}),
    "dDF NaN": dict(nombre="x", dDF=float("nan")),
    "dDF lleva DF a más de 100 %": dict(nombre="x", dDF=0.2),
    "campo desconocido": dict(nombre="x", mult_magico=2),
    "sin nombre": dict(nombre=" "),
}


@pytest.mark.parametrize("nombre", list(CASOS_ESCENARIO))
def test_escenarios_invalidos_se_rechazan(datos, nombre):
    esc = CASOS_ESCENARIO[nombre]
    with pytest.raises(modelo.ErrorDeValidacion):
        modelo.aplicar_ajustes(datos, esc)
    with pytest.raises(modelo.ErrorDeValidacion):
        modelo.ejecutar_escenarios(datos, [dict(nombre="Base"), esc])


def test_t_mult_menos_uno_ya_no_devuelve_produccion(datos):
    """En V1.1 t_mult=-1 daba 784.11825 t/día con tiempos negativos; en V1.2 se rechaza."""
    with pytest.raises(modelo.ErrorDeValidacion) as e:
        modelo.ejecutar_escenarios(datos, [dict(nombre="Base"), dict(nombre="malo", t_mult=-1)])
    assert "t_mult" in str(e.value)


def test_escenarios_validos_pasan(datos):
    for esc in modelo.ESCENARIOS_BASE:
        assert modelo.validar_escenario(esc) == []
    assert modelo.validar_escenario(dict(nombre="ok", t_obligatorio_mult=1.0, t_improd_mult=0.5)) == []


def test_ninguna_produccion_nan_o_infinita(datos):
    for esc in modelo.ESCENARIOS_BASE:
        r = modelo.resolver(modelo.aplicar_ajustes(datos, esc))
        assert math.isfinite(r["ton_int"]) and r["ton_int"] >= 0
        for f in r["coef"]["frentes"]:
            assert all(v >= 0 and math.isfinite(v) for v in f["h"].values()) and f["t_ocup"] > 0


def test_objetivo_invalido(datos):
    with pytest.raises(modelo.ErrorDeValidacion):
        modelo.resolver(datos, "ganancia")
