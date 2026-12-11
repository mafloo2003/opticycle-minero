"""
datos_mina.py   (esquema de datos V1.2)
=======================================
Base de datos de la MINA SUBTERRÁNEA FICTICIA "Cerro Alto".

Todos los números son inventados (con órdenes de magnitud realistas) para construir y probar el modelo.

CLASIFICACIÓN DE LOS TIEMPOS (V1.2)
-----------------------------------
  SEGURIDAD (obligatorios, NO reducibles)  : ventilación/reingreso, desatado de rocas, estabilización/curado del relleno
  TÉCNICO OBLIGATORIO (NO reducible)       : habilitación del siguiente corte
  IMPRODUCTIVO REDUCIBLE                   : maniobras/esperas de camión y scoop, traslados y esperas en el frente
Los escenarios de mejora solo pueden actuar sobre los tiempos improductivos reducibles.
"""
from copy import deepcopy

ESQUEMA_VERSION = "1.2"

# Orden del ciclo de operaciones mineras
ETAPAS = ["perforacion", "voladura", "carguio", "limpieza", "transporte", "relleno"]

NOMBRE_ETAPA = {
    "perforacion": "Perforación",
    "voladura": "Voladura",
    "carguio": "Carguío",
    "limpieza": "Limpieza",
    "transporte": "Transporte",
    "relleno": "Relleno",
}

# Tipos de labor: no tienen la misma secuencia de actividades
TIPO_CYR = "Corte y relleno"
TIPO_DESARROLLO = "Desarrollo"
TIPOS_LABOR = (TIPO_CYR, TIPO_DESARROLLO)

# Categorías de tiempo
CAT_OPERACION = "Operación"
CAT_SEGURIDAD = "Seguridad (fijo)"
CAT_TECNICO = "Técnico obligatorio (fijo)"
CAT_IMPRODUCTIVO = "Improductivo reducible"
CAT_ECONOMICO = "Económico"

# (clave, categoría, descripción, unidad, valor)
PARAM_META = [
    ("guardias_dia", CAT_OPERACION, "Guardias por día", "guardias", 2),
    ("horas_efectivas_guardia", CAT_OPERACION, "Horas efectivas por guardia (sin charla, traslado ni refrigerio)", "h", 9.0),
    ("dias_mes", CAT_OPERACION, "Días operativos por mes (horizonte de planeamiento agregado; los disparos son enteros por mes)", "días", 26),
    ("vel_cargado_kmh", CAT_OPERACION, "Velocidad del camión cargado", "km/h", 12.0),
    ("vel_vacio_kmh", CAT_OPERACION, "Velocidad del camión vacío", "km/h", 18.0),
    ("factor_llenado", CAT_OPERACION, "Factor de llenado de la tolva del camión", "fracción", 0.90),
    ("vel_scoop_cargado_kmh", CAT_OPERACION, "Velocidad del scooptram cargado (acarreo frente -> cámara de acopio)", "km/h", 8.0),
    ("vel_scoop_vacio_kmh", CAT_OPERACION, "Velocidad del scooptram vacío", "km/h", 10.0),
    ("llenado_cuchara", CAT_OPERACION, "Factor de llenado de la cuchara en el carguío principal", "fracción", 0.85),
    ("llenado_cuchara_limpieza", CAT_OPERACION, "Factor de llenado de la cuchara en la limpieza final (material disperso)", "fracción", 0.60),
    ("limpieza_con_scoop", CAT_OPERACION, "La limpieza final la hace el scoop y comparte sus horas (1 = sí, 0 = cuadrilla aparte)", "1 / 0", 1),
    ("pct_limpieza_final", CAT_OPERACION, "MATERIAL REMANENTE: % del tonelaje roto que queda en el piso tras el carguío principal y se recoge en la limpieza final", "%", 12.0),
    ("t_ventilacion_h", CAT_SEGURIDAD, "Ventilación y reingreso por disparo", "h", 1.0),
    ("t_desatado_h", CAT_SEGURIDAD, "Desatado de rocas en el frente por disparo", "h", 0.5),
    ("t_curado_relleno_h", CAT_SEGURIDAD, "Estabilización / curado del relleno antes del siguiente corte (espera, solo corte y relleno; valor ficticio MUY sensible)", "h", 6.0),
    ("t_habilitacion_h", CAT_TECNICO, "Habilitación del siguiente corte (sostenimiento, replanteo, servicios; solo corte y relleno)", "h", 1.0),
    ("t_fijo_transporte_min", CAT_IMPRODUCTIVO, "Tiempo fijo por viaje de camión (maniobra + descarga + espera)", "min", 6.0),
    ("t_fijo_scoop_min", CAT_IMPRODUCTIVO, "Tiempo fijo por ciclo de scoop (carga + descarga + maniobra)", "min", 1.5),
    ("t_improductivo_h", CAT_IMPRODUCTIVO, "Traslados de equipos y esperas en el frente por disparo", "h", 0.5),
    ("precio_oro_usd_oz", CAT_ECONOMICO, "Precio del oro (ficticio)", "US$/oz", 2400.0),
    ("recuperacion_pct", CAT_ECONOMICO, "Recuperación metalúrgica", "%", 88.0),
    ("costo_operativo_usd_t", CAT_ECONOMICO, "Costo operativo mina (ficticio)", "US$/t", 70.0),
]
PARAM_CLAVES = [p[0] for p in PARAM_META]
PARAM_DEFECTO = {c: v for c, _cat, _d, _u, v in PARAM_META}

# Tiempos fijos agrupados por categoría (para los escenarios)
PARAMS_SEGURIDAD_Y_TECNICOS = ["t_ventilacion_h", "t_desatado_h", "t_curado_relleno_h", "t_habilitacion_h"]
PARAMS_IMPRODUCTIVOS = ["t_fijo_transporte_min", "t_fijo_scoop_min", "t_improductivo_h"]

# Frentes de trabajo (tajos, galerías y cruceros) de la mina ficticia
FRENTES = [
    dict(id="F1", nombre="TJ-410 Veta Esperanza", tipo_labor=TIPO_CYR,
         ancho_m=3.5, alto_m=3.5, long_taladro_m=3.5, n_taladros=42, eficiencia_avance=0.90,
         densidad_t_m3=2.9, ley_au_gt=4.8, distancia_m=450, dist_scoop_m=150, ratio_relleno=0.85, disparos_max=2),
    dict(id="F2", nombre="TJ-520 Veta Esperanza", tipo_labor=TIPO_CYR,
         ancho_m=4.0, alto_m=4.0, long_taladro_m=3.6, n_taladros=48, eficiencia_avance=0.90,
         densidad_t_m3=2.9, ley_au_gt=6.2, distancia_m=700, dist_scoop_m=220, ratio_relleno=0.85, disparos_max=2),
    dict(id="F3", nombre="GL-330 Galería de desarrollo", tipo_labor=TIPO_DESARROLLO,
         ancho_m=3.0, alto_m=3.0, long_taladro_m=3.2, n_taladros=34, eficiencia_avance=0.92,
         densidad_t_m3=2.8, ley_au_gt=3.1, distancia_m=300, dist_scoop_m=100, ratio_relleno=0.30, disparos_max=2),
    dict(id="F4", nombre="TJ-640 Veta Rosario", tipo_labor=TIPO_CYR,
         ancho_m=4.0, alto_m=3.5, long_taladro_m=3.5, n_taladros=46, eficiencia_avance=0.90,
         densidad_t_m3=2.9, ley_au_gt=5.5, distancia_m=900, dist_scoop_m=250, ratio_relleno=0.90, disparos_max=2),
    dict(id="F5", nombre="CX-450 Crucero mineralizado", tipo_labor=TIPO_DESARROLLO,
         ancho_m=3.5, alto_m=3.5, long_taladro_m=3.4, n_taladros=40, eficiencia_avance=0.90,
         densidad_t_m3=2.8, ley_au_gt=2.4, distancia_m=600, dist_scoop_m=180, ratio_relleno=0.50, disparos_max=2),
]
COLUMNAS_FRENTE = [
    "id", "nombre", "tipo_labor", "ancho_m", "alto_m", "long_taladro_m", "n_taladros", "eficiencia_avance",
    "densidad_t_m3", "ley_au_gt", "distancia_m", "dist_scoop_m", "ratio_relleno", "disparos_max",
]

# Equipos y recursos por etapa
#   n    : número de equipos / cuadrillas (ENTERO)
#   df   : disponibilidad física (fracción)
#   ut   : utilización (fracción)
#   rend : rendimiento (según la unidad indicada). En "carguio" es la CAPACIDAD DE CUCHARA (t), no una productividad.
EQUIPOS = {
    "perforacion": dict(equipo="Jumbo electrohidráulico 2 brazos", n=2, df=0.88, ut=0.80, rend=38.0, unidad="m/h"),
    "voladura":    dict(equipo="Cuadrilla de carguío de explosivos", n=2, df=0.95, ut=0.90, rend=28.0, unidad="taladros/h"),
    "carguio":     dict(equipo="Scooptram (LHD) 4 yd3", n=2, df=0.85, ut=0.80, rend=6.0, unidad="t/cuchara"),
    "limpieza":    dict(equipo="Cuadrilla de limpieza (solo si el scoop no limpia)", n=2, df=0.95, ut=0.85, rend=5.0, unidad="m3/h"),
    "transporte":  dict(equipo="Camión subterráneo 15 t", n=2, df=0.85, ut=0.75, rend=15.0, unidad="t/viaje"),
    "relleno":     dict(equipo="Planta de relleno detrítico", n=1, df=0.85, ut=0.90, rend=40.0, unidad="m3/h"),
}
UNIDAD_CUCHARA = "t/cuchara"
CUCHARA_MIN_T, CUCHARA_MAX_T = 0.5, 40.0      # rango plausible de capacidad de cuchara (t)

# Definición de cada etapa (para el informe)
DEFINICION_ETAPAS = {
    "perforacion": "Perforación de taladros con jumbo. Horas-jumbo por disparo = (N° taladros x longitud) / rendimiento (m/h). Ocupa el frente (secuencial).",
    "voladura": "Carguío de explosivos, amarre y disparo. Horas-cuadrilla = N° taladros / rendimiento (taladros/h). Ocupa el frente (secuencial).",
    "carguio": "Carguío y acarreo con scooptram del material roto (1 - r) x T hasta la cámara de acopio. Horas-LHD = viajes x ciclo del scoop; viajes = toneladas / (cuchara x llenado). Ocupa el frente (secuencial).",
    "limpieza": "Limpieza final del piso del material remanente r x T (r = pct_limpieza_final). Si 'limpieza_con_scoop' = 1 la hace el mismo scoop (comparte sus horas); si es 0, una cuadrilla (r x volumen / m3/h). Ocupa el frente (secuencial).",
    "transporte": "Acarreo en camiones desde la cámara de acopio hasta el ore pass o superficie. Se ejecuta EN PARALELO con el ciclo del frente (no lo ocupa). Horas-camión = viajes x tiempo de ciclo del viaje.",
    "relleno": "Relleno de los vacíos. En corte y relleno la colocación ocupa el frente y va seguida de habilitación y curado (espera). En desarrollo el relleno es diferido: consume planta pero no ocupa el frente.",
}

ALCANCE_MODELO = (
    "ALCANCE: modelo de PLANIFICACIÓN AGREGADA MENSUAL (programación lineal entera). Dimensiona la capacidad de la "
    "operación en horas-equipo y ocupación de frentes para un mes de N días operativos. No es un modelo de "
    "programación diaria de guardias, de asignación de equipos individuales a labores, ni una simulación de eventos."
)

DESCRIPCION_MINA = [
    "MINA SUBTERRÁNEA FICTICIA 'CERRO ALTO'  -  esquema de datos V1.2",
    "Operación aurífera de vetas, método de corte y relleno + labores de desarrollo, producción de referencia ~700-1 100 t/día.",
    "Datos ficticios elaborados para la tarea de Investigación de Operaciones Mineras (UNT).",
    "Ciclo de operaciones: PERFORACIÓN -> VOLADURA -> CARGUÍO -> LIMPIEZA -> TRANSPORTE -> RELLENO.",
    "Hojas: Meta (versión del esquema), Parametros (con categoría de tiempos), Frentes, Equipos, Calculos (horas por disparo).",
    ALCANCE_MODELO,
]


def datos_ejemplo():
    """Devuelve una copia independiente de la base de datos de ejemplo (esquema V1.2)."""
    return {
        "parametros": dict(PARAM_DEFECTO),
        "frentes": deepcopy(FRENTES),
        "equipos": deepcopy(EQUIPOS),
    }
