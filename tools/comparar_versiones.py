"""Genera docs/COMPARACION_V1_0_V1_1_V1_2_V1_3.md con cifras calculadas por los cuatro motores.

Uso:  python tools/comparar_versiones.py
"""
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import modelo as m2                                   # noqa: E402
from datos_mina import TIPO_CYR, datos_ejemplo, datos_equivalente_v1_2   # noqa: E402
from legacy import modelo_v1_0 as m0, modelo_v1_1 as m1, modelo_v1_2 as m12   # noqa: E402
from legacy.datos_v1_2 import datos_ejemplo as d12    # noqa: E402
from legacy.datos_v1_0 import datos_ejemplo as d0     # noqa: E402
from legacy.datos_v1_1 import datos_ejemplo as d1     # noqa: E402


def _f(x, n=2):
    return f"{x:,.{n}f}"


def resumen():
    r0, r1, r12, r2 = (m0.analizar(d0(), "toneladas"), m1.analizar(d1(), "toneladas"),
                       m12.analizar(d12(), "toneladas"), m2.analizar(datos_ejemplo(), "toneladas"))
    mg = [m0.resolver(d0(), "margen")["margen_int"], m1.resolver(d1(), "margen")["margen_int"],
          m12.resolver(d12(), "margen")["margen_int"], m2.resolver(datos_ejemplo(), "margen")["agregados"]["margen_neto"]]
    j = [m0.resolver(m0.aplicar_ajustes(d0(), {"dN": {"perforacion": 1}}))["ton_int"],
         m1.resolver(m1.aplicar_ajustes(d1(), {"dN": {"perforacion": 1}}))["ton_int"],
         m12.resolver(m12.aplicar_ajustes(d12(), {"nombre": "j", "dN": {"perforacion": 1}}))["ton_int"],
         m2.resolver(m2.aplicar_ajustes(datos_ejemplo(), {"nombre": "j", "dN": {"perforacion": 1}}))["ton_int"]]
    rs = [r0, r1, r12, r2]
    filas = [
        ("Producción entera (t/día; V1.3 = solo MINERAL)", [r["ton_int"] for r in rs]),
        ("Relajación continua (t/día)", [r["ton_lp"] for r in rs]),
        ("Disparos por mes", [r["disparos_mes"] for r in rs]),
        ("Margen máximo (S/día; V1.3 = margen NETO)", mg),
        ("+1 jumbo (t/día)", j),
    ]
    out = ["| Indicador | V1.0 | V1.1 | V1.2 | V1.3 |", "|---|---:|---:|---:|---:|"]
    for n, v in filas:
        d = 0 if "Disparos" in n else 2
        out.append(f"| {n} | " + " | ".join(_f(x, d) for x in v) + " |")
    out.append("| Cuello de botella (V1.3 = limitante principal conjunta) | " + " | ".join(
        [r0["cuello"], r1["cuello"], r12["cuello"], r2["limitantes"]["principal"]["nombre"]]) + " |")
    return "\n".join(out)


def escenarios():
    e0 = m0.ejecutar_escenarios(d0(), m0.ESCENARIOS_BASE)
    e1 = m1.ejecutar_escenarios(d1(), m1.ESCENARIOS_BASE)
    e12 = m12.ejecutar_escenarios(d12(), m12.ESCENARIOS_BASE)
    e2 = m2.ejecutar_escenarios(datos_ejemplo(), m2.ESCENARIOS_BASE)
    out = ["### V1.0", "", "| Escenario | t/día |", "|---|---:|"]
    out += [f"| {e['nombre']} | {_f(e['ton_int'], 1)} |" for e in e0]
    out += ["", "### V1.1", "", "| Escenario | t/día |", "|---|---:|"]
    out += [f"| {e['nombre']} | {_f(e['ton_int'], 1)} |" for e in e1]
    for tit, ee in (("V1.2", e12), ("V1.3 (mineral aprovechable)", e2)):
        out += ["", f"### {tit}", "", "| Escenario | t/día | Δ vs base | Estado del solver |", "|---|---:|---:|---|"]
        out += [f"| {e['nombre']} | {_f(e['ton_int'], 1)} | {e['delta_pct']:+.1f} % | {'óptimo probado' if e['optima'] else e.get('estado', '')} |" for e in ee]
    return "\n".join(out)


def cadena_v12():
    """Descompone la diferencia V1.1 -> V1.2 agregando un cambio por vez (acumulativo)."""
    p1 = d1(); p1["parametros"]["pct_limpieza_final"] = 0.0
    pasos = [("V1.1 tal como se auditó (limpieza 12 % mal contada)", m1.resolver(d1())["ton_int"])]
    pasos.append(("V1.1 con remanente 0 (referencia común)", m1.resolver(p1)["ton_int"]))
    d = d12()
    from datos_mina import TIPO_DESARROLLO
    d["parametros"].update(pct_limpieza_final=0.0, t_curado_relleno_h=0.0, t_habilitacion_h=0.0, t_improductivo_h=0.0)
    for f in d["frentes"]:
        f["tipo_labor"] = TIPO_DESARROLLO
    pasos.append(("V1.2 en modo compatibilidad (mismo resultado)", m12.resolver(d)["ton_int"]))
    original = d12()["parametros"]
    d["parametros"]["pct_limpieza_final"] = original["pct_limpieza_final"]
    pasos.append(("+ material remanente con balance de masas", m12.resolver(d)["ton_int"]))
    d["parametros"]["t_improductivo_h"] = original["t_improductivo_h"]
    pasos.append(("+ tiempos improductivos en el frente", m12.resolver(d)["ton_int"]))
    for f, orig in zip(d["frentes"], d12()["frentes"]):
        f["tipo_labor"] = orig["tipo_labor"]
    pasos.append(("+ relleno ocupa el frente en Corte y relleno", m12.resolver(d)["ton_int"]))
    d["parametros"]["t_habilitacion_h"] = original["t_habilitacion_h"]
    pasos.append(("+ habilitación del siguiente corte", m12.resolver(d)["ton_int"]))
    d["parametros"]["t_curado_relleno_h"] = original["t_curado_relleno_h"]
    pasos.append(("+ curado del relleno (espera) = V1.2 completo", m12.resolver(d)["ton_int"]))
    out = ["| Paso | t/día | Cambio |", "|---|---:|---:|"]
    prev = None
    for n, v in pasos:
        out.append(f"| {n} | {_f(v, 4)} | {'' if prev is None else f'{v - prev:+.4f}'} |")
        prev = v
    return "\n".join(out)


def cadena_v13():
    """Descompone V1.2 -> V1.3 incorporando un cambio por vez a la base equivalente a V1.2."""
    obj = datos_ejemplo()
    d = datos_equivalente_v1_2()
    pasos = [("V1.2 (base equivalente en el motor V1.3)", d)]

    def copiar(campos, nombre):
        import copy
        n = copy.deepcopy(pasos[-1][1])
        for f, fo in zip(n["frentes"], obj["frentes"]):
            for c in campos:
                f[c] = fo[c]
        pasos.append((nombre, n))
        return n

    copiar(["dilucion_pct"], "+ dilución por frente (8–10 %)")
    copiar(["recuperacion_minera_pct"], "+ recuperación minera por frente (92–94 %)")
    import copy
    n = copy.deepcopy(pasos[-1][1])
    n["parametros"]["ley_corte_gt"] = obj["parametros"]["ley_corte_gt"]
    n["parametros"]["ley_desmonte_gt"] = obj["parametros"]["ley_desmonte_gt"]
    n["frentes"][2]["ley_au_gt"] = obj["frentes"][2]["ley_au_gt"]
    pasos.append(("+ ley de corte y F3 como galería de desmonte (ley 0.4 g/t)", n))
    copiar(["reserva_mineral_t", "limite_explotacion_pct"], "+ reservas y límites de explotación")
    copiar(["avance_min_m_mes"], "+ avance mínimo (F3 30 m/mes, F5 24 m/mes) = V1.3 completo")
    out = ["| Paso | Mineral t/día | Cambio |", "|---|---:|---:|"]
    prev = None
    for nombre, dd in pasos:
        v = m2.resolver(dd)["ton_int"]
        out.append(f"| {nombre} | {_f(v, 4)} | {'' if prev is None else f'{v - prev:+.4f}'} |")
        prev = v
    return "\n".join(out), prev


def sensibilidad_curado():
    out = ["| Curado del relleno (h) | t/día entero | t/día continuo | Cuello |", "|---:|---:|---:|---|"]
    for h in (3, 6, 9, 12, 18, 24):
        d = datos_ejemplo(); d["parametros"]["t_curado_relleno_h"] = float(h)
        r = m2.resolver(d)
        out.append(f"| {h} | {_f(r['ton_int'], 2)} | {_f(r['ton_lp'], 2)} | {r['cuello']} |")
    return "\n".join(out)


def sensibilidad_dilucion():
    out = ["| Dilución en todos los frentes (%) | Mineral t/día | Manipulado t/día | Ley diluida g/t | Margen neto S/día |", "|---:|---:|---:|---:|---:|"]
    for dl in (0, 5, 10, 15, 20, 30):
        d = datos_ejemplo()
        for f in d["frentes"]:
            f["dilucion_pct"] = float(dl)
        r = m2.resolver(d)
        a = r["agregados"]
        out.append(f"| {dl} | {_f(r['ton_int'], 2)} | {_f(a['ton_manipuladas'], 2)} | {_f(a['ley_diluida'], 2)} | {_f(a['margen_neto'], 0)} |")
    return "\n".join(out)


def principal():
    r = m2.analizar(datos_ejemplo())
    ag = r["agregados"]
    lim = r["limitantes"]
    out = ["| Magnitud | Valor |", "|---|---:|",
           f"| Mineral aprovechable | {_f(ag['ton_mineral'])} t/día |", f"| Desmonte de dilución | {_f(ag['ton_desmonte_dilucion'])} t/día |",
           f"| Desmonte a botadero | {_f(ag['ton_desmonte_botadero'])} t/día |", f"| Total manipulado | {_f(ag['ton_manipuladas'])} t/día |",
           f"| Ley de diseño → diluida | {_f(ag['ley_diseno'])} → {_f(ag['ley_diluida'])} g/t |",
           f"| Recuperación minera / metalúrgica | {_f(ag['recuperacion_minera_pct'], 1)} % / {_f(ag['recuperacion_metalurgica_pct'], 0)} % |",
           f"| Fino recuperado | {_f(ag['fino_oz'])} oz/día |", f"| Ingresos | {_f(ag['ingreso'], 0)} S/día |",
           f"| Costos variables | {_f(ag['costo_variable'], 0)} S/día |", f"| Costo de equipos + fijo de mina | {_f(ag['costo_fijo_equipos'] + ag['costo_fijo_mina'], 0)} S/día |",
           f"| Margen neto | {_f(ag['margen_neto'], 0)} S/día |", f"| Costo por t de mineral | {_f(ag['costo_usd_t_mineral'])} S/t |",
           f"| Disparos por mes | {r['disparos_mes']} |", f"| Estado del solver | {r['solver']['estado']} |"]
    orden = [f"{x['nombre']} (+{x['ganancia']:.2f} t/día)" for x in lim["filas"] if x["ganancia"] > 1e-9]
    return "\n".join(out), "; ".join(orden)


def main():
    cad13, fin = cadena_v13()
    tabla13, limitantes = principal()
    texto = f"""# Comparación de resultados V1.0 · V1.1 · V1.2 · V1.3

Generado automáticamente por `tools/comparar_versiones.py` con la base de datos de ejemplo de cada versión.
Los motores V1.0, V1.1 y V1.2 están congelados en `legacy/` y las pruebas verifican que reproducen las cifras
auditadas. **Todos los parámetros de ejemplo son ficticios.**

## 1. Caso base (maximizar toneladas/día)

{resumen()}

**Las cifras de V1.3 no son comparables una a una con las de V1.2** porque la producción cambió de definición:
V1.2 contaba todo el material roto; V1.3 cuenta solo el **mineral aprovechable** (tras dilución, recuperación minera
y ley de corte), mientras que los equipos siguen moviendo todo el material manipulado. La sección 2 descompone la
diferencia.

## 2. Por qué cambia V1.2 → V1.3 (descomposición acumulativa)

{cad13}

El avance mínimo no altera el óptimo porque el plan ya supera F3 = 30 m/mes y F5 = 24 m/mes (costo de oportunidad 0); solo actuaría si se subiera la meta. Cada fila incorpora un solo cambio al anterior; el último valor ({_f(fin, 4)}) coincide con el caso base de V1.3.
Los cambios son decisiones de modelado, no errores corregidos: V1.2 suponía dilución 0, recuperación minera 100 %,
todo el material como mineral y sin metas de desarrollo ni reservas. En modo de equivalencia (dilución 0,
recuperación minera 100 %, ley de corte 0, sin costos específicos ni mínimos, reservas ilimitadas, sin avance
mínimo) el motor V1.3 reproduce V1.2 exactamente (747.2853 t/día, 177 disparos/mes), y las pruebas lo verifican
contra el código V1.2 congelado.

## 3. Resultado detallado de V1.3 (base ficticia)

{tabla13}

Restricciones que limitan el objetivo, ordenadas por el aumento que produce relajarlas 10 %: {limitantes}.
En este caso los equipos tienen holgura: el límite lo ponen la ocupación de los frentes, el máximo de disparos y la
reserva. Identificar solo el recurso más utilizado (perforación, 86 %) habría señalado una restricción que no limita
el objetivo.

## 4. Escenarios por versión

{escenarios()}

En V1.2 y V1.3 ningún escenario reduce ventilación, reingreso, desatado, curado ni habilitación.

## 5. Sensibilidad a la dilución (V1.3)

{sensibilidad_dilucion()}

## 6. Sensibilidad al curado del relleno (V1.3)

{sensibilidad_curado()}

El curado (6 h) y los mínimos técnicos son **marcadores de posición ficticios**. Deben reemplazarse por los valores del
diseño de relleno y del estándar de la mina (y marcarse «Validado» con su fuente) antes de usar el resultado para decidir.

## 7. Descomposición histórica V1.1 → V1.2

{cadena_v12()}

## 8. Defectos corregidos en versiones anteriores

| Defecto | Versión | Corrección |
|---|---|---|
| `t_mult = -1` aceptado (tiempos negativos, 784.1 t/día) | V1.1 | `validar_datos` y `validar_escenario` lo rechazan (V1.2) |
| Escenarios que reducen ventilación/desatado | V1.1 | Solo se pueden aumentar (≥ 1) (V1.2) |
| `KeyError: 'disparos_max'` al importar base V1.0 | V1.1 | Lectura por encabezado + migración con avisos (V1.2) |
| Limpieza 12 % sin balance de masas | V1.1 | `pct_limpieza_final` = material remanente (V1.2) |
| Solución heurística presentada como óptima | V1.1 | Estado, cota, brecha y verificación posterior (V1.2) |
| «MEJOR INVERSIÓN» sin costos | V1.1 | Ampliación productiva (V1.2); margen incremental con costos de equipos (V1.3) |
| Un tiempo de seguridad podía escribirse como 0 | V1.2 | Mínimos técnicos configurables; mínimo 0 genera aviso «PROTECCIÓN DESACTIVADA» (V1.3) |
| `build_exe.bat` con `py` sin versión (Python 3.14, errores NumPy/MinGW) | V1.2 | Python 3.12 explícito + venv + wheels fijas + códigos de salida + autotest (V1.3) |
"""
    destino = RAIZ / "docs" / "COMPARACION_V1_0_V1_1_V1_2_V1_3.md"
    destino.write_text(texto, encoding="utf-8")
    print("escrito", destino)


if __name__ == "__main__":
    main()
