"""
datos_mina.py
=============
Base de datos de la MINA SUBTERRÁNEA FICTICIA "Cerro Alto".

Todos los números de este archivo son inventados (pero con órdenes de magnitud
realistas) para poder construir y probar el modelo de optimización.
Se pueden editar desde el programa o desde el Excel de la base de datos.
"""
from copy import deepcopy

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

# (clave, descripción, unidad, valor)
PARAM_META = [
    ("guardias_dia", "Guardias por día", "guardias", 2),
    ("horas_efectivas_guardia", "Horas efectivas por guardia (sin charla, traslado ni refrigerio)", "h", 9.0),
    ("dias_mes", "Días operativos por mes (horizonte de planeamiento; los disparos son enteros por mes)", "días", 26),
    ("t_ventilacion_h", "Tiempo de ventilación y reingreso por disparo", "h", 1.0),
    ("t_fijo_transporte_min", "Tiempo fijo por viaje de camión (maniobra + descarga + espera)", "min", 6.0),
    ("vel_cargado_kmh", "Velocidad del camión cargado", "km/h", 12.0),
    ("vel_vacio_kmh", "Velocidad del camión vacío", "km/h", 18.0),
    ("factor_llenado", "Factor de llenado de la tolva del camión", "fracción", 0.90),
    ("vel_scoop_cargado_kmh", "Velocidad del scooptram cargado (acarreo frente -> cámara de acopio)", "km/h", 8.0),
    ("vel_scoop_vacio_kmh", "Velocidad del scooptram vacío", "km/h", 10.0),
    ("t_fijo_scoop_min", "Tiempo fijo por ciclo de scoop (carga + descarga + maniobra)", "min", 1.5),
    ("llenado_cuchara", "Factor de llenado de la cuchara del scoop", "fracción", 0.85),
    ("limpieza_con_scoop", "La limpieza la hace el scoop y comparte sus horas (1 = sí, 0 = cuadrilla aparte)", "1 / 0", 1),
    ("pct_limpieza_final", "Material roto que queda para la limpieza final del piso (si limpia el scoop)", "%", 12.0),
    ("t_desatado_h", "Tiempo de desatado de rocas en el frente por disparo", "h", 0.5),
    ("precio_oro_usd_oz", "Precio del oro (ficticio)", "US$/oz", 2400.0),
    ("recuperacion_pct", "Recuperación metalúrgica", "%", 88.0),
    ("costo_operativo_usd_t", "Costo operativo mina (ficticio)", "US$/t", 70.0),
]

# Frentes de trabajo (tajos, galerías y cruceros) de la mina ficticia
FRENTES = [
    dict(id="F1", nombre="TJ-410 Veta Esperanza", tipo="Corte y relleno",
         ancho_m=3.5, alto_m=3.5, long_taladro_m=3.5, n_taladros=42, eficiencia_avance=0.90,
         densidad_t_m3=2.9, ley_au_gt=4.8, distancia_m=450, dist_scoop_m=150, ratio_relleno=0.85, disparos_max=2),
    dict(id="F2", nombre="TJ-520 Veta Esperanza", tipo="Corte y relleno",
         ancho_m=4.0, alto_m=4.0, long_taladro_m=3.6, n_taladros=48, eficiencia_avance=0.90,
         densidad_t_m3=2.9, ley_au_gt=6.2, distancia_m=700, dist_scoop_m=220, ratio_relleno=0.85, disparos_max=2),
    dict(id="F3", nombre="GL-330 Galería de desarrollo", tipo="Desarrollo",
         ancho_m=3.0, alto_m=3.0, long_taladro_m=3.2, n_taladros=34, eficiencia_avance=0.92,
         densidad_t_m3=2.8, ley_au_gt=3.1, distancia_m=300, dist_scoop_m=100, ratio_relleno=0.30, disparos_max=2),
    dict(id="F4", nombre="TJ-640 Veta Rosario", tipo="Corte y relleno",
         ancho_m=4.0, alto_m=3.5, long_taladro_m=3.5, n_taladros=46, eficiencia_avance=0.90,
         densidad_t_m3=2.9, ley_au_gt=5.5, distancia_m=900, dist_scoop_m=250, ratio_relleno=0.90, disparos_max=2),
    dict(id="F5", nombre="CX-450 Crucero mineralizado", tipo="Desarrollo",
         ancho_m=3.5, alto_m=3.5, long_taladro_m=3.4, n_taladros=40, eficiencia_avance=0.90,
         densidad_t_m3=2.8, ley_au_gt=2.4, distancia_m=600, dist_scoop_m=180, ratio_relleno=0.50, disparos_max=2),
]

# Equipos y recursos por etapa
#   n    : número de equipos / cuadrillas
#   df   : disponibilidad física (fracción)
#   ut   : utilización (fracción)
#   rend : rendimiento (según la unidad indicada)
EQUIPOS = {
    "perforacion": dict(equipo="Jumbo electrohidráulico 2 brazos", n=2, df=0.88, ut=0.80, rend=38.0, unidad="m/h"),
    "voladura":    dict(equipo="Cuadrilla de carguío de explosivos", n=2, df=0.95, ut=0.90, rend=28.0, unidad="taladros/h"),
    "carguio":     dict(equipo="Scooptram (LHD) 4 yd3", n=2, df=0.85, ut=0.80, rend=6.0, unidad="t/cuchara"),
    "limpieza":    dict(equipo="Cuadrilla de desatado y limpieza", n=2, df=0.95, ut=0.85, rend=25.0, unidad="m3/h"),
    "transporte":  dict(equipo="Camión subterráneo 15 t", n=2, df=0.85, ut=0.75, rend=15.0, unidad="t/viaje"),
    "relleno":     dict(equipo="Planta de relleno detrítico", n=1, df=0.85, ut=0.90, rend=40.0, unidad="m3/h"),
}

# Interpretación de cada etapa (para el informe)
DEFINICION_ETAPAS = {
    "perforacion": "Perforación de taladros con jumbo. Horas-jumbo por disparo = (N° taladros x longitud) / rendimiento (m/h).",
    "voladura": "Carguío de explosivos, amarre y disparo. Horas-cuadrilla = N° taladros / rendimiento (taladros/h).",
    "carguio": "Carguío y acarreo del mineral roto con scooptram (LHD) desde el frente hasta la cámara de acopio / ore pass. Horas-LHD = viajes x ciclo del scoop; viajes = toneladas / (cuchara x llenado); ciclo = tiempo fijo + distancia/vel. cargado + distancia/vel. vacío.",
    "limpieza": "Limpieza final del piso de la labor. Si 'limpieza_con_scoop' = 1 la hace el mismo scooptram (comparte sus horas); si es 0, una cuadrilla aparte (volumen roto / m3/h). El desatado de rocas es un tiempo fijo por disparo en el frente.",
    "transporte": "Acarreo en camiones hasta el ore pass o superficie. Horas-camión = viajes x tiempo de ciclo del viaje.",
    "relleno": "Relleno de los vacíos dejados. Horas-planta = (volumen x ratio de relleno) / rendimiento (m3/h).",
}


def datos_ejemplo():
    """Devuelve una copia independiente de la base de datos de ejemplo."""
    return {
        "parametros": {c: v for c, _d, _u, v in PARAM_META},
        "frentes": deepcopy(FRENTES),
        "equipos": deepcopy(EQUIPOS),
    }


DESCRIPCION_MINA = [
    "MINA SUBTERRÁNEA FICTICIA 'CERRO ALTO'",
    "Operación aurífera de vetas, método de corte y relleno, producción de referencia ~700-1 000 t/día.",
    "Datos ficticios elaborados para la tarea de Investigación de Operaciones Mineras (UNT).",
    "Ciclo de operaciones: PERFORACIÓN -> VOLADURA -> CARGUÍO -> LIMPIEZA -> TRANSPORTE -> RELLENO.",
    "Hojas: Parametros (generales), Frentes (labores de trabajo), Equipos (recursos por etapa), Calculos (horas por disparo).",
]
