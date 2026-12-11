# Comparación de resultados V1.0 · V1.1 · V1.2 · V1.3

Generado automáticamente por `tools/comparar_versiones.py` con la base de datos de ejemplo de cada versión.
Los motores V1.0, V1.1 y V1.2 están congelados en `legacy/` y las pruebas verifican que reproducen las cifras
auditadas. **Todos los parámetros de ejemplo son ficticios.**

## 1. Caso base (maximizar toneladas/día)

| Indicador | V1.0 | V1.1 | V1.2 | V1.3 |
|---|---:|---:|---:|---:|
| Producción entera (t/día; V1.3 = solo MINERAL) | 772.55 | 777.93 | 747.29 | 593.33 |
| Relajación continua (t/día) | 773.38 | 779.02 | 748.93 | 594.48 |
| Disparos por mes | 163 | 162 | 177 | 146 |
| Margen máximo (S/día; V1.3 = margen NETO) | 211,544.64 | 227,071.20 | 166,972.55 | 127,470.39 |
| +1 jumbo (t/día) | 989.52 | 1,078.40 | 785.56 | 593.33 |
| Cuello de botella (V1.3 = limitante principal conjunta) | Perforación | Perforación | Perforación | Ocupación F2 |

**Las cifras de V1.3 no son comparables una a una con las de V1.2** porque la producción cambió de definición:
V1.2 contaba todo el material roto; V1.3 cuenta solo el **mineral aprovechable** (tras dilución, recuperación minera
y ley de corte), mientras que los equipos siguen moviendo todo el material manipulado. La sección 2 descompone la
diferencia.

## 2. Por qué cambia V1.2 → V1.3 (descomposición acumulativa)

| Paso | Mineral t/día | Cambio |
|---|---:|---:|
| V1.2 (base equivalente en el motor V1.3) | 747.2853 |  |
| + dilución por frente (8–10 %) | 744.8774 | -2.4079 |
| + recuperación minera por frente (92–94 %) | 717.1495 | -27.7279 |
| + ley de corte y F3 como galería de desmonte (ley 0.4 g/t) | 607.0497 | -110.0998 |
| + reservas y límites de explotación | 593.3262 | -13.7236 |
| + avance mínimo (F3 30 m/mes, F5 24 m/mes) = V1.3 completo | 593.3262 | +0.0000 |

El avance mínimo no altera el óptimo porque el plan ya supera F3 = 30 m/mes y F5 = 24 m/mes (costo de oportunidad 0); solo actuaría si se subiera la meta. Cada fila incorpora un solo cambio al anterior; el último valor (593.3262) coincide con el caso base de V1.3.
Los cambios son decisiones de modelado, no errores corregidos: V1.2 suponía dilución 0, recuperación minera 100 %,
todo el material como mineral y sin metas de desarrollo ni reservas. En modo de equivalencia (dilución 0,
recuperación minera 100 %, ley de corte 0, sin costos específicos ni mínimos, reservas ilimitadas, sin avance
mínimo) el motor V1.3 reproduce V1.2 exactamente (747.2853 t/día, 177 disparos/mes), y las pruebas lo verifican
contra el código V1.2 congelado.

## 3. Resultado detallado de V1.3 (base ficticia)

| Magnitud | Valor |
|---|---:|
| Mineral aprovechable | 593.33 t/día |
| Desmonte de dilución | 53.98 t/día |
| Desmonte a botadero | 31.39 t/día |
| Total manipulado | 678.69 t/día |
| Ley de diseño → diluida | 4.48 → 4.07 g/t |
| Recuperación minera / metalúrgica | 95.3 % / 88 % |
| Fino recuperado | 74.51 oz/día |
| Ingresos | 178,814 S/día |
| Costos variables | 37,536 S/día |
| Costo de equipos + fijo de mina | 13,808 S/día |
| Margen neto | 127,470 S/día |
| Costo por t de mineral | 86.53 S/t |
| Disparos por mes | 146 |
| Estado del solver | ÓPTIMO (probado por HiGHS) |

Restricciones que limitan el objetivo, ordenadas por el aumento que produce relajarlas 10 %: Ocupación F2 (+14.46 t/día); Ocupación F1 (+12.56 t/día); Límite de disparos F5 (+11.58 t/día); Reserva / límite de explotación F4 (+11.44 t/día).
En este caso los equipos tienen holgura: el límite lo ponen la ocupación de los frentes, el máximo de disparos y la
reserva. Identificar solo el recurso más utilizado (perforación, 86 %) habría señalado una restricción que no limita
el objetivo.

## 4. Escenarios por versión

### V1.0

| Escenario | t/día |
|---|---:|
| Base | 772.5 |
| +1 jumbo | 989.5 |
| +1 jumbo +1 LHD | 989.5 |
| Disponibilidad +5 pts | 814.1 |
| Rendimientos +10 % | 849.8 |
| Tiempos fijos -20 % | 773.5 |
| Optimista | 1,061.9 |
| Pesimista | 657.6 |

### V1.1

| Escenario | t/día |
|---|---:|
| Base | 777.9 |
| +1 jumbo | 1,078.4 |
| +1 scoop (LHD) | 777.9 |
| +1 jumbo +1 LHD | 1,078.4 |
| Disponibilidad +5 pts | 819.5 |
| Rendimientos +10 % | 854.7 |
| Tiempos fijos -20 % | 779.8 |
| Optimista | 1,127.0 |
| Pesimista | 662.3 |

### V1.2

| Escenario | t/día | Δ vs base | Estado del solver |
|---|---:|---:|---|
| Base | 747.3 | +0.0 % | óptimo probado |
| +1 jumbo | 785.6 | +5.1 % | óptimo probado |
| +1 scoop (LHD) | 747.3 | +0.0 % | óptimo probado |
| +1 jumbo +1 LHD | 785.6 | +5.1 % | óptimo probado |
| Disponibilidad +5 pts | 785.6 | +5.1 % | óptimo probado |
| Rendimientos +10 % | 800.6 | +7.1 % | óptimo probado |
| Improductivos -20 % | 747.3 | +0.0 % | óptimo probado |
| Optimista | 800.6 | +7.1 % | óptimo probado |
| Pesimista | 639.3 | -14.4 % | óptimo probado |

### V1.3 (mineral aprovechable)

| Escenario | t/día | Δ vs base | Estado del solver |
|---|---:|---:|---|
| Base | 593.3 | +0.0 % | óptimo probado |
| +1 jumbo | 593.3 | +0.0 % | óptimo probado |
| +1 scoop (LHD) | 593.3 | +0.0 % | óptimo probado |
| +1 jumbo +1 LHD | 593.3 | +0.0 % | óptimo probado |
| Disponibilidad +5 pts | 593.3 | +0.0 % | óptimo probado |
| Rendimientos +10 % | 602.7 | +1.6 % | óptimo probado |
| Improductivos -20 % | 593.3 | +0.0 % | óptimo probado |
| Optimista | 602.7 | +1.6 % | óptimo probado |
| Pesimista | 545.0 | -8.1 % | óptimo probado |

En V1.2 y V1.3 ningún escenario reduce ventilación, reingreso, desatado, curado ni habilitación.

## 5. Sensibilidad a la dilución (V1.3)

| Dilución en todos los frentes (%) | Mineral t/día | Manipulado t/día | Ley diluida g/t | Margen neto S/día |
|---:|---:|---:|---:|---:|
| 0 | 593.33 | 624.71 | 4.42 | 128,972 |
| 5 | 593.33 | 655.94 | 4.21 | 128,103 |
| 10 | 589.28 | 686.14 | 3.99 | 126,071 |
| 15 | 583.96 | 718.40 | 3.77 | 123,090 |
| 20 | 374.04 | 531.24 | 4.46 | 99,903 |
| 30 | 374.04 | 598.03 | 3.92 | 98,046 |

## 6. Sensibilidad al curado del relleno (V1.3)

| Curado del relleno (h) | t/día entero | t/día continuo | Cuello |
|---:|---:|---:|---|
| 3 | 634.83 | 638.25 | Ninguna etapa saturada |
| 6 | 593.33 | 594.48 | Ninguna etapa saturada |
| 9 | 556.61 | 560.92 | Ninguna etapa saturada |
| 12 | 515.32 | 522.94 | Ninguna etapa saturada |
| 18 | 459.56 | 467.29 | Ninguna etapa saturada |
| 24 | 423.06 | 428.45 | Ninguna etapa saturada |

El curado (6 h) y los mínimos técnicos son **marcadores de posición ficticios**. Deben reemplazarse por los valores del
diseño de relleno y del estándar de la mina (y marcarse «Validado» con su fuente) antes de usar el resultado para decidir.

## 7. Descomposición histórica V1.1 → V1.2

| Paso | t/día | Cambio |
|---|---:|---:|
| V1.1 tal como se auditó (limpieza 12 % mal contada) | 777.9348 |  |
| V1.1 con remanente 0 (referencia común) | 778.7773 | +0.8425 |
| V1.2 en modo compatibilidad (mismo resultado) | 778.7773 | +0.0000 |
| + material remanente con balance de masas | 778.7773 | +0.0000 |
| + tiempos improductivos en el frente | 776.9446 | -1.8326 |
| + relleno ocupa el frente en Corte y relleno | 773.1437 | -3.8009 |
| + habilitación del siguiente corte | 769.3428 | -3.8009 |
| + curado del relleno (espera) = V1.2 completo | 747.2853 | -22.0574 |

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
