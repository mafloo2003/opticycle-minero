# OPTICYCLE MINERO V1.5 — Guía de sustentación

Caso académico ficticio, no diseño operativo validado. Abra el EXE generado por build_exe.bat en Windows 64 bits. En Resultados, los porcentajes de las imágenes representan utilización de recursos del plan entero, no telemetría. Un recurso activo no equivale necesariamente a la principal limitante económica.

## Ejercicio en vivo
1. Abra Simulador personalizado y capture la base actual.
2. Seleccione el parámetro, introduzca el nuevo valor y pulse Agregar / actualizar cambio.
3. Pulse Comparar planes. Puede combinar cambios. La base activa queda intacta.
4. Lea producción diaria y mensual, costo diario y mensual, costo unitario y margen. Exporte CSV si desea conservar la comparación.
5. Limpie cambios para otro ejercicio. Para aplicar cambios a la base activa, edite los módulos de configuración y resuelva de nuevo.

Costo total = suma de costos variables + fijos de equipos + fijos de mina. Costo unitario = costo total dividido entre la masa correspondiente (mineral recuperado, material manipulado o alimentación a planta). Si no hay masa, no está definido. El costo mensual es el diario multiplicado por días operativos de cada escenario. Incluye planta cuando está parametrizada. No representa CAPEX ni flujo de caja completo.

## Limitaciones
El modelo conserva tarifas de transporte y carguío por tonelada; las distancias afectan tiempos y capacidades, no directamente esas tarifas. Número de taladros y geometría son entradas independientes: no se infiere un diseño de perforación automáticamente. Limpieza no tiene una línea variable separada; no duplicar costos de scoop. El plan es agregado mensual, no un cronograma ni una simulación física. Las imágenes son ilustrativas. No usar para decisiones de seguridad reales.
