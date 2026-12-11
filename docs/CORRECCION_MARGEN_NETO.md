# Corrección V1.3.1 — contribución vs. margen neto

## Problema
`resolver()` devolvía `margen_int` = Σ contribución por frente (ingresos − costos variables). Los costos fijos (equipos +
mina) no estaban en ese valor, pero `_valor_obj()` lo usaba para comparar corridas con objetivo económico.
Un escenario que solo agrega equipo (+1 Jumbo) mantiene la contribución y sube el costo fijo: el delta salía 0 %.

| | Contribución | Costos fijos | Margen neto |
|---|---:|---:|---:|
| Base | 141,278.079574 | 13,807.692308 | 127,470.387266 |
| +1 Jumbo | 141,278.079574 | 15,269.230769 | 126,008.848805 |
| Δ | 0 | +1,461.54 | −1,461.54 (−1.15 %) |

## Qué se decidió
1. **Formulación del optimizador intacta.** Dentro de una corrida, CF no depende de d_f, así que
   max(contribución) ≡ max(margen neto). El solver, su cota y su brecha siguen en contribución.
2. **Comparación entre corridas = margen neto** (`_valor_obj`), porque entre corridas CF cambia.
3. **Variación %** = (valor − base)/|base|·100 con la base negativa bien tratada (menos pérdida = mejora positiva);
   base = 0 → `None` (la variación absoluta `delta_abs` siempre existe).

## Contrato de datos (lo que debe cambiar la interfaz)
| Estructura | Campo | Antes | Ahora |
|---|---|---|---|
| `resolver()` | `margen_int` | contribución | **margen neto** (alias de `margen_neto_int`) |
| `resolver()` | `contribucion_int`, `costo_fijo_equipos`, `costo_fijo_mina`, `costo_fijo_total`, `margen_neto_int` | — | nuevos (S/día) |
| `resolver()` | `obj_magnitud`, `obj_unidad`, `comparacion_magnitud`, `comparacion_unidad` | — | etiquetas de lo que maximiza el solver y de lo que se compara |
| `resolver()` | `obj_lp_margen_neto`, `obj_int_margen_neto` | — | `obj_lp/obj_int − costo_fijo_total` (None con objetivo toneladas) |
| `res["solver"]` | `magnitud`, `unidad`, `costo_fijo_total`, `valor_margen_neto`, `cota_margen_neto`, `cota_relajacion_margen_neto`, `brecha_rel_margen_neto` | — | nuevos; `valor`, `cota`, `brecha_*` siguen en la magnitud del solver (contribución si objetivo = margen) |
| `res["plan"][k]` | `contribucion_int` | — | nuevo; `margen_int` queda **obsoleto** (= contribución del frente; los costos fijos no se asignan a frentes). Rotular «Contribución» |
| `ejecutar_escenarios()` | `margen_int` | contribución | **margen neto** |
| idem | `contribucion_int`, `costo_fijo_total`, `costo_fijo_equipos`, `costo_fijo_mina`, `valor_objetivo`, `valor_base`, `objetivo_comparado`, `objetivo_unidad`, `delta_abs` | — | nuevos |
| idem | `delta_pct` | float (0.0 si base ≤ 0) | **float o `None`** (None si la base es 0): la UI debe mostrar «n/d» |
| `res["limitantes"]` | `ganancia_rel_pct` | float | **float o `None`**; `magnitud`, `base_margen_neto` nuevos; `ganancia` con objetivo margen es Δ contribución = Δ margen neto |
| `res["ampliaciones"]["filas"][i]` | `delta_contribucion`, `delta_margen_neto` | — | nuevos; `margen_incremental` = `delta_margen_neto` |
| `res["adicional"]`, `delta_obj` | — | Δ contribución | Δ **margen neto** (con objetivo margen; incluye el costo de la unidad) |

Textos: con objetivo margen las recomendaciones ya no dicen «ampliación productiva sin costos»; indican el efecto en
margen neto y rotulan las magnitudes del LP como «S/día de contribución».

Excel: Resumen (fila «Margen neto del plan», «Contribución», «Costos fijos», «Margen neto»), Plan_optimo
(«Contribución S/día»), Escenarios («Contribución» + «Margen neto» + «Costos fijos» + «Objetivo comparado» +
«Variación absoluta»; «n/d» si la base es 0), Solver (valores y cotas en ambas magnitudes), Ampliaciones
(«Margen neto incremental», «Δ contribución»), Limitantes (magnitud rotulada).

Con costos fijos = 0 (modo de equivalencia V1.2) contribución = margen neto y las cifras V1.0–V1.2 no cambian.
