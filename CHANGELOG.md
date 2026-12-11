# Changelog

## V1.5.1 (repositorio público)
- Se retiró el logo de la Universidad Nacional de Trujillo y las menciones institucionales (no hay autorización de uso).
  La barra superior muestra ahora el nombre del programa. Sin cambios en el motor.
- Se añadieron `LICENSE` (MIT), `.gitignore`, flujo de pruebas en GitHub Actions, capturas en `docs/img/` y la
  guía de uso y pruebas en `docs/`.

## V1.5.1 — Soles, rótulos y documentación
- **Moneda: soles (S/) en lugar de dólares** en interfaz, Excel, motor, documentación y pruebas. Los *valores* no se
  convirtieron: los parámetros de ejemplo son ficticios y ahora se interpretan en soles (p. ej. el precio del oro). Para
  usar dólares reales habría que añadir un tipo de cambio. Los nombres internos (`precio_oro_usd_oz`, `costo_mes_usd`) se
  conservan para no romper bases ni pruebas. Las bases Excel antiguas con encabezados «US$» se siguen importando.
- Simulador: «Costo planta (S/t alimentada)» pasa a «Costo total por t alimentada a planta (S/t)» (es costo total, no solo planta);
  arranca con la base actual ya capturada.
- Interfaz: pie del menú lateral ya no se corta.
- Pruebas: `tests/test_v151_soles.py` (5). Total 240.

## V1.5 — Simulador personalizado y guía de sustentación
- `sustentacion.py`: compara la base con un plan modificado (parámetros, frentes y equipos; sin tiempos de seguridad) sin
  alterar la base activa; exporta CSV. `docs/GUIA_SUSTENTACION_V15.md`. Imágenes por etapa en `assets/`
  (`build_exe.bat` las incluye con `--add-data`).

## V1.4 — Revisión
- Ver `docs/AUDITORIA_V1_4.md`.


## V1.3.1 UI — Integración
- Interfaz conserva el rediseño V1.3 UI; adapta contribución, margen neto y porcentajes no definidos.
- Pruebas de integración de escenarios y base cero.

## V1.3.1 — Corrección: contribución vs. margen neto (auditoría independiente)
- **Defecto:** `margen_int` era la contribución (antes de costos fijos); `_valor_obj()` y `ejecutar_escenarios()` comparaban
  escenarios con ella. «+1 Jumbo» mostraba 0 % aunque el margen neto bajaba S/1,461.54/día (127,470.39 → 126,008.85).
- Resultados con campos explícitos: `contribucion_int`, `costo_fijo_equipos`, `costo_fijo_mina`, `costo_fijo_total`,
  `margen_neto_int`; `margen_int` pasa a ser el margen NETO (en el plan por frente es obsoleto y vale la contribución).
- El solver sigue maximizando la contribución (equivalente al margen neto con costos fijos constantes en la corrida);
  su valor, cota y brecha se informan además en margen neto y con unidad/etiqueta (`solver["magnitud"]`, `["unidad"]`).
- Escenarios y ampliaciones se comparan por margen neto. Variación % = (valor − base)/|base|; `None` si la base es 0.
- Excel: ningún encabezado presenta la contribución como margen neto; columnas nuevas de costos fijos, objetivo comparado y
  variación absoluta. Pruebas nuevas: `tests/test_v13_margen_neto.py` (14). Detalle: `docs/CORRECCION_MARGEN_NETO.md`.

## V1.3 — Realismo minero, desarrollo, economía y ejecutable reproducible
Conserva todo V1.0–V1.2 (153 pruebas heredadas intactas). El motor V1.3 en «modo de equivalencia» reproduce V1.2
exactamente (747.2853 t/día, 177 disparos/mes).

### Realismo minero
- Dilución (D = desmonte / (mineral + desmonte)), recuperación minera (distinta de la metalúrgica), ley de corte y
  ley del desmonte de dilución, por frente. Un frente cuya ley diluida queda bajo la ley de corte es **desmonte**.
- Se calculan toneladas de mineral, de desmonte, ley diluida, metal a planta, metal perdido y fino. Los balances de
  masa y de metal se verifican en cada resolución.
- El objetivo productivo maximiza **mineral aprovechable**; las restricciones de equipos usan **todo el material manipulado**.

### Desarrollo y preparación
- Avance mínimo mensual por frente, reserva disponible y límite de explotación → cotas inferior y superior de disparos.
- Si las metas no se pueden cumplir, `ErrorFactibilidad` explica qué meta falla y por qué (PL elástico); botón
  «Verificar factibilidad» en la interfaz.

### Modelo económico
- Costos unitarios por operación (perforación, voladura, carguío, transporte, relleno, planta, desmonte), costo
  mensual por unidad de equipo y costo fijo de mina. El costo general por tonelada solo cubre lo no desglosado
  (sin doble conteo).
- Comparación de ampliaciones: producción adicional, costo adicional (variable + equipos) y margen incremental.

### Seguridad y validaciones
- Mínimos técnicos configurables (`min_t_*`): un tiempo por debajo de su mínimo se rechaza. Un mínimo de 0 se
  admite pero genera «PROTECCIÓN DESACTIVADA».
- Cada parámetro tiene estado **Ficticio** o **Validado** (este exige fuente); se guarda en Excel y se avisa en pantalla.

### Restricciones limitantes
- Análisis conjunto: se relaja 10 % cada restricción (equipos, ocupación de frentes, límite de disparos, reservas) y
  se ordena por mejora del objetivo; los avances mínimos se informan como obligaciones con costo de oportunidad.

### Interfaz y Excel
- Tarjetas de indicadores, pestañas «Mineral y economía», «Limitantes y desarrollo» y «Trazabilidad» (fórmula y números
  de cada magnitud). Esquema Excel 1.3 con migración de bases 1.0/1.1/1.2 (con avisos) y hojas nuevas de resultados.

### Ejecutable (Windows)
- `build_exe.bat` reescrito: Python 3.12 de 64 bits explícito (`py -3.12`), entorno virtual `.venv_build`, solo wheels
  con versiones fijas (`requirements.txt`), PyInstaller desde el venv, código de salida revisado en cada paso, borra el
  exe anterior y ejecuta `OptimizadorMinero.exe --autotest` para validar el exe recién creado.
  *No pudo probarse en Windows desde el entorno de desarrollo (Linux).*

### Cambios numéricos
- Con los datos de ejemplo V1.3 la producción baja de 747.29 a 593.33 t/día de mineral **por diseño** (ver
  `docs/COMPARACION_V1_0_V1_1_V1_2_V1_3.md`). Los parámetros nuevos son ficticios.

## V1.2 — Rigor matemático y minero
Conserva todas las mejoras de V1.1 (scoops, distancias de acarreo, planificación mensual, limpieza con scoop).

### Seguridad minera
- Los tiempos se clasifican en **seguridad** (ventilación/reingreso, desatado, curado del relleno), **técnico
  obligatorio** (habilitación) e **improductivo reducible** (maniobras, traslados, esperas).
- Se elimina el multiplicador genérico `t_mult`. Los escenarios usan `t_improd_mult` ∈ [0.25, 3] y
  `t_obligatorio_mult` ∈ [1, 3] (solo puede aumentar).
- Las recomendaciones nunca sugieren reducir ventilación, reingreso, desatado ni estabilización del relleno.

### Ciclo de corte y relleno
- Tipo de labor por frente: «Corte y relleno» o «Desarrollo».
- En corte y relleno, la colocación del relleno y la habilitación ocupan el frente y el curado es una espera.
- Se distinguen horas-equipo, actividades secuenciales, paralelas (transporte) y esperas.
- Alcance declarado: planificación agregada mensual.

### Validación
- `validar_datos()` y `validar_escenario()` centralizadas, aplicadas antes de coeficientes, resolución,
  importación de Excel y escenarios. Rechazan negativos, NaN, infinitos, velocidades no positivas,
  recuperación > 100 %, equipos fraccionarios, ids duplicados, multiplicadores inválidos, turnos > 24 h
  y `t_mult = -1`.

### Excel
- Lectura por **nombre de encabezado**, hoja `Meta` con versión de esquema, detección de V1.0/V1.1 y migración
  explícita con avisos. Corrige `KeyError: 'disparos_max'` al abrir bases V1.0.
- Un rendimiento de carguío de 60 t/h ya no se interpreta como cuchara de 60 t.

### Limpieza con scoop
- `pct_limpieza_final` = material remanente (fracción de la masa rota). Balance: T_carg + T_limp = T.
- Carguío y limpieza comparten un único conjunto de horas-scoop, sin doble contabilización, con desglose en la interfaz y el Excel.

### Solucionador
- Se informan estado, factibilidad, cota, brecha y tiempo. Tras la solución entera se verifican todas las restricciones.
- Una solución no probada óptima nunca se muestra como óptima y no se fabrica por redondeo.

### Recomendaciones
- «MEJOR INVERSIÓN» → «MEJOR AMPLIACIÓN PRODUCTIVA (sin considerar costos incrementales)».
- Restricciones activas de la relajación continua y del modelo entero se informan por separado.

### Consistencia
- Huella SHA-256 de datos y objetivo; al cambiar datos u objetivo se invalidan resultados y escenarios y se bloquea la exportación.

### Pruebas y documentación
- Suite `pytest` (regresión V1.0/V1.1, validación, seguridad, corte y relleno, balances de masa, solver, Excel, consistencia, GUI).
- `docs/MODELO_MATEMATICO.md`, `docs/COMPARACION_V1_0_V1_1_V1_2.md`, `tools/comparar_versiones.py`.

### Cambio de resultados
Los resultados difieren de V1.1 **a propósito** (base: 777.9 → 747.3 t/día). Ver la descomposición en la comparación.

## V1.1
Scoops por distancia, minería subterránea, planificación mensual, escenarios ampliados.

## V1.0
Primera versión: modelo de programación entera por frente con escenarios y exportación a Excel.

## V1.4 — Sustentación
- Simulador de cambios múltiples sobre una copia congelada de la base, comparación con el mismo objetivo, exportación CSV y explicación de restricciones y disparos.
- Rechazo explícito de NaN e infinitos en la conversión de entradas.
- Motor económico y esquema Excel sin cambios. Diez casos de prueba adicionales.
