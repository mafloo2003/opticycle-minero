"""Configuración común de pytest: raíz del proyecto en sys.path y datos de ejemplo."""
import pathlib
import sys
from copy import deepcopy

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
DATOS_DIR = pathlib.Path(__file__).resolve().parent / "data"
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from datos_mina import datos_ejemplo, datos_equivalente_v1_2  # noqa: E402


@pytest.fixture
def datos():
    """Base V1.2 expresada en el esquema V1.3 (modo de compatibilidad): reproduce exactamente los resultados de V1.2.

    Las 153 pruebas heredadas de V1.2 usan este fixture, por eso siguen verificando las cifras de V1.2 (747.2853 t/día).
    """
    return datos_equivalente_v1_2()


@pytest.fixture
def datos_v13():
    """Base de ejemplo V1.3 (dilución, reservas, avance mínimo, costos y mínimos técnicos activos)."""
    return datos_ejemplo()


@pytest.fixture
def datos_compat():
    """V1.2 en MODO COMPATIBILIDAD con V1.1: sin remanente, sin curado, sin habilitación,
    sin improductivos y con todos los frentes como 'Desarrollo' (relleno fuera del frente)."""
    from datos_mina import TIPO_DESARROLLO
    d = datos_equivalente_v1_2()
    d["parametros"].update(pct_limpieza_final=0.0, t_curado_relleno_h=0.0, t_habilitacion_h=0.0, t_improductivo_h=0.0)
    for f in d["frentes"]:
        f["tipo_labor"] = TIPO_DESARROLLO
    return d


@pytest.fixture
def copia():
    return deepcopy
