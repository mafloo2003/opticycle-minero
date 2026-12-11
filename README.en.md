# OPTICYCLE MINERO — Underground mining operations optimizer

[Español](README.md) · [MIT license](LICENSE)

![Tests](https://github.com/mafloo2003/opticycle-minero/actions/workflows/tests.yml/badge.svg)

A Python desktop application for aggregate monthly production planning in a fictional underground gold mine. Mixed-integer linear programming (MILP) with SciPy/HiGHS selects integer blasting rounds per working face to maximize daily recoverable ore tonnage or modeled net margin.

![Application results](docs/img/resultados.png)

## Features

- Equipment capacity, face occupancy, reserves and minimum development constraints.
- Mass and metal balances, dilution, mining and metallurgical recovery, cutoff grade.
- Daily and monthly operating costs, unit costs and incremental fleet economics.
- Bottleneck analysis, scenario comparison and a custom sensitivity simulator.
- Excel input/output, validation, calculation traceability and automated regression tests.

## Example results

The fictional Cerro Alto baseline yields approximately 593.33 t/day of recoverable ore, S/ 51,343.45/day in modeled costs and S/ 86.53/t of ore. These are academic example values, not field measurements.

## Installation

Python 3.12 (64-bit) is the target environment. Tk and a graphical display are required.

```bash
git clone https://github.com/mafloo2003/opticycle-minero.git
cd opticycle-minero
python -m pip install --only-binary=:all: -r requirements.txt
python app.py
```

On Windows, `build_exe.bat` builds the standalone executable. Run tests with `python -m pytest -q` (Linux headless: `xvfb-run -a python -m pytest -q`).

## Architecture and documentation

- `modelo.py`: optimization, mass/metal balances, economics and constraints.
- `datos_mina.py`: sample inputs and parameter metadata.
- `app.py`: Tkinter interface; `sustentacion.py`: sensitivity comparison.
- `excel_io.py`: spreadsheet import/export; `tests/`: automated tests.
- [User and test guide (Spanish)](docs/Guia_definitiva_OPTICYCLE_MINERO_V1_5_1.pdf)
- [Mathematical formulation (Spanish)](docs/MODELO_MATEMATICO.md)
- [Version history](CHANGELOG.md)

## Scope

Deterministic aggregate monthly planning, not shift scheduling, discrete-event simulation, blast design or geotechnical engineering. All example inputs are fictional; currency labels are Peruvian soles without currency conversion. Not suitable for real mining decisions without independent engineering validation.

## Author

Flores Carrion Carlos Manuel ([@mafloo2003](https://github.com/mafloo2003)). Developed with assistance from Claude (Anthropic) and ChatGPT (OpenAI).
