# OPTICYCLE MINERO

![tests](https://github.com/mafloo2003/opticycle-minero/actions/workflows/tests.yml/badge.svg)

**Optimizador del ciclo de operaciones mineras** para una mina subterránea ficticia (*Cerro Alto*).
Aplicación de escritorio en Python (Tkinter) que decide **cuántos disparos por mes** conviene hacer en cada frente
para maximizar el mineral aprovechable (t/día) o el margen neto (S/día), respetando la capacidad de cada etapa del ciclo:
**perforación → voladura → carguío → limpieza → transporte → relleno**.

![Resultados](docs/img/resultados.png)

[English version](README.en.md)

## Qué hace
- **Optimización entera (MILP)** con HiGHS (`scipy`): variable = disparos/mes por frente; la relajación continua aporta
  cota y precios sombra; el plan final es entero, con estado, brecha y verificación posterior de las restricciones.
- **Material y metal por disparo**: dilución, recuperación minera y metalúrgica, ley de corte (frentes bajo corte = desmonte),
  con balances de masa y de metal verificados.
- **Desarrollo y reservas**: avance mínimo mensual, reserva y límite de explotación; si el problema es infactible, explica por qué.
- **Economía**: contribución (ingresos − costos variables) separada de margen neto (− costos fijos); los escenarios se comparan por margen neto.
- **Limitantes**: relaja cada restricción un 10 % y mide cuánto mejora el objetivo (no se elige por mayor utilización).
- **Escenarios y simulador**: compara alternativas de flota, disponibilidad y rendimientos, y cambios de cualquier dato contra la base, sin alterarla.
- **Seguridad**: los tiempos de ventilación, desatado, curado y habilitación tienen un mínimo y ningún escenario los reduce.
- **Excel**: importa y exporta bases de datos y resultados.

| Limitantes | Mineral y economía |
| --- | --- |
| ![Limitantes](docs/img/limitantes.png) | ![Mineral y economía](docs/img/mineral_economia.png) |

## Alcance y límites (léelo antes de usarlo)
- Es **planificación mensual agregada y determinista**: dimensiona horas-equipo y ocupación de frentes para un mes.
  No programa turnos, no asigna una máquina a una labor, no simula eventos y no modela incertidumbre (sin Monte Carlo).
- El modelo tiene **seis etapas fijas** y frentes de *corte y relleno* o *desarrollo*. Otros métodos de explotación no encajan solo cargando datos.
- **Todos los datos de ejemplo son ficticios** y no están calibrados. Los importes se muestran en soles (S/) por
  rotulado; los valores no se convirtieron desde dólares. No lo uses para decisiones reales.
- Los nombres internos de datos conservan `usd` (por ejemplo `precio_oro_usd_oz`) por compatibilidad con bases antiguas.

## Instalación y uso
Requiere **Python 3.12 (64 bits)**.

```bash
git clone https://github.com/mafloo2003/opticycle-minero.git
cd opticycle-minero
python -m pip install --only-binary=:all: -r requirements.txt
python app.py
```

En Windows también puedes hacer doble clic en `ejecutar.bat`. Para generar el `.exe` ejecuta `build_exe.bat` (Windows).

## Compilar para Windows

Ejecuta `build_exe.bat` con Python 3.12 de 64 bits. El script instala dependencias, ejecuta pruebas y genera `dist/OptimizadorMinero.exe`. El ejecutable no se incluye en el código fuente.

## Usar tus propios datos
Con **Importar Excel…** se carga una base con el formato de `Base_de_datos_Mina_Cerro_Alto.xlsx` (hojas Parametros,
Frentes y Equipos). El archivo se lee por nombre de columna y se valida antes de cargarlo. Para empezar, abre ese
archivo, reemplaza los valores y guárdalo con otro nombre.

## Pruebas

La integración continua usa `requirements-ci.txt` con versiones fijadas para las pruebas; `requirements.txt` conserva el entorno original de compilación de Windows.
```bash
python -m pytest -q          # 240 pruebas (la interfaz necesita pantalla; en Linux: xvfb-run -a python -m pytest -q)
```

## Documentación
- [`docs/Guia_definitiva_OPTICYCLE_MINERO_V1_5_1.pdf`](docs/Guia_definitiva_OPTICYCLE_MINERO_V1_5_1.pdf): guía paso a paso de la interfaz, con pruebas y resultados esperados.
- [`docs/MODELO_MATEMATICO.md`](docs/MODELO_MATEMATICO.md): formulación del modelo.
- [`docs/CORRECCION_MARGEN_NETO.md`](docs/CORRECCION_MARGEN_NETO.md) y [`docs/AUDITORIA_V1_4.md`](docs/AUDITORIA_V1_4.md): auditorías y correcciones.
- [`CHANGELOG.md`](CHANGELOG.md): historial de versiones.

## Estructura
```
modelo.py        motor: datos → material/metal por disparo → MILP → economía y limitantes
excel_io.py      importación/exportación de Excel (esquema 1.3, migra bases antiguas)
datos_mina.py    base de datos de ejemplo y metadatos de parámetros
sustentacion.py  simulador: cambios sobre la base y comparación de planes
app.py           interfaz (Tkinter)
legacy/          motores V1.0–V1.2 congelados para pruebas de regresión
tests/           240 pruebas
```

## Hoja de ruta
- [ ] Separar `app.py` en un módulo por pantalla.
- [ ] Más pruebas automáticas de interfaz.
- [ ] Plantilla de datos descargable y mensajes de error de importación por hoja y fila.
- [ ] Selector de moneda (símbolo y nombre) guardado en el Excel.
- [ ] Publicar el `.exe` de Windows en *Releases*.

## Autoría
Proyecto de Flores Carrion Carlos Manuel, desarrollado con asistencia de Claude (Anthropic) y ChatGPT (OpenAI).

## Licencia
[MIT](LICENSE)
