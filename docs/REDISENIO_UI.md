# V1.3 UI — rediseño de interfaz

- Navegación lateral por análisis, configuración y documentación; apertura en Resultados.
- Paleta azul industrial / turquesa, tarjetas KPI, tablas, gráficos, paneles desplazables.
- Se conservan los nueve módulos y los comandos de importación, exportación, edición y cálculo.
- La gráfica de escenarios económicos muestra el margen neto ya calculado por el motor. La tabla distingue contribución de margen neto; Δ motor conserva el valor entregado por el motor (contribución en modo margen). No se modifica la optimización.
- Se añadieron dos pruebas de interfaz; las 205 pruebas originales y las dos nuevas pasaron en Linux con Python 3.13 y pantalla virtual. Windows/Python 3.12 y el EXE deben verificarse localmente con build_exe.bat; no se modificaron las dependencias ni los scripts BAT de Claude.
- Los archivos modelo.py, datos_mina.py, excel_io.py y el Excel se conservaron sin modificaciones.

## Observaciones para el motor (pendientes de Claude)
En `modelo.py`, `margen_int` y `_valor_obj` representan contribución antes de costos fijos, aunque `margen_neto` sí está calculado en agregados. En modo margen, la base devuelve contribución 141278.079574 USD/d y margen neto 127470.387266 USD/d; +1 jumbo devuelve igual contribución y margen neto 126008.848805 USD/d. El delta de escenario es 0%, aunque el margen neto cae 1461.54 USD/d. El optimizador puede usar contribución si los costos fijos son constantes dentro de cada corrida, pero la comparación entre flotas requiere margen neto. Revisar exportaciones y delta con bases negativas o cero. No se cambia el motor en esta revisión de diseño.
