"""Comparación reproducible de escenarios, sin modificar la base activa."""
from copy import deepcopy
import math
import modelo
from datos_mina import PARAM_META, ETAPAS, NOMBRE_ETAPA, CAT_MINIMO, CAT_SEGURIDAD, CAT_TECNICO

FRENTES = {'ancho_m':'Ancho (m)', 'alto_m':'Altura de labor (m)', 'long_taladro_m':'Longitud de taladro (m)', 'n_taladros':'Número de taladros', 'eficiencia_avance':'Eficiencia de avance (0–1)', 'densidad_t_m3':'Densidad (t/m³)', 'ley_au_gt':'Ley (g/t)', 'distancia_m':'Distancia camión (m)', 'dist_scoop_m':'Distancia scoop (m)', 'ratio_relleno':'Ratio relleno', 'disparos_max':'Máximo disparos/día', 'dilucion_pct':'Dilución (%)', 'recuperacion_minera_pct':'Recuperación minera (%)', 'avance_min_m_mes':'Avance mínimo (m/mes)', 'reserva_mineral_t':'Reserva (t)', 'limite_explotacion_pct':'Límite explotación (%)'}
EQUIPOS = {'n':'Unidades', 'df':'Disponibilidad (0–1)', 'ut':'Utilización (0–1)', 'rend':'Rendimiento (unidad del equipo)', 'costo_mes_usd':'Costo mensual por unidad (S/)'}

def catalogo(d):
    c = {}
    for k, cat, desc, u, _ in PARAM_META:
        if cat not in (CAT_MINIMO, CAT_SEGURIDAD, CAT_TECNICO):
            c[f'General | {desc} [{u}]'] = ('parametros', k)
    for i,f in enumerate(d['frentes']):
        for k,label in FRENTES.items(): c[f"{f['id']} | {label}"] = ('frentes',i,k)
    for e in ETAPAS:
        for k,label in EQUIPOS.items(): c[f'{NOMBRE_ETAPA[e]} | {label}'] = ('equipos',e,k)
    return c

def valor(d, ruta):
    for k in ruta: d=d[k]
    return d

def modificar(base, cambios):
    d=deepcopy(base)
    permitidas=set(catalogo(base).values())
    for ruta,v in cambios.items():
        if ruta not in permitidas or not math.isfinite(v): raise ValueError('Parámetro no permitido o valor no finito.')
        padre=valor(d,ruta[:-1]); padre[ruta[-1]]=v
        if ruta[0]=='parametros':
            d.setdefault('estado_parametros',{})[ruta[-1]]={'estado':'Ficticio','fuente':''}
    modelo.exigir_datos_validos(d)
    return d

METRICAS=[('Mineral (t/día)','ton_mineral'),('Material (t/día)','ton_manipuladas'),('Desmonte (t/día)','ton_desmonte'),('Ley diluida (g/t)','ley_diluida'),('Oro recuperado (oz/día)','fino_oz'),('Ingresos (S/día)','ingreso'),('Costo total (S/día)','costo_total'),('Costo mineral (S/t)','costo_usd_t_mineral'),('Margen neto (S/día)','margen_neto')]

def comparar(base,cambios,objetivo):
    d=modificar(base,cambios)
    a,b=modelo.resolver(base,objetivo),modelo.resolver(d,objetivo)
    filas=[]
    for label,k in METRICAS:
        x,y=a['agregados'][k],b['agregados'][k]
        if k=='costo_usd_t_mineral':
            x=x if a['ton_int']>0 else None; y=y if b['ton_int']>0 else None
        delta=y-x if x is not None and y is not None else None
        filas.append((label,x,y,delta,100*delta/abs(x) if delta is not None and x else None))
    def extra(r, dias):
        g=r['agregados']; c=g['costo_total']
        return [g['ton_mineral']*dias,c*dias,g['costo_variable'],g['costo_fijo_equipos']+g['costo_fijo_mina'],
                c/g['ton_manipuladas'] if g['ton_manipuladas']>0 else None,
                c/g['ton_planta'] if g['ton_planta']>0 else None,
                *g['costos_variables'].values()]
    from datos_mina import NOMBRE_LINEA_COSTO
    labels=['Mineral (t/mes)','Costo total (S/mes)','Costo variable (S/día)','Costo fijo (S/día)',
            'Costo material (S/t)','Costo total por t alimentada a planta (S/t)']+[NOMBRE_LINEA_COSTO[k]+' (S/día)' for k in a['agregados']['costos_variables']]
    for label,x,y in zip(labels,extra(a,base['parametros']['dias_mes']),extra(b,d['parametros']['dias_mes'])):
        delta=y-x if x is not None and y is not None else None
        filas.append((label,x,y,delta,100*delta/abs(x) if delta is not None and x else None))
    return d,a,b,filas


def costos(r, dias):
    """Desglose contable del plan, sin duplicar costos ni imputar limpieza separada."""
    from datos_mina import NOMBRE_LINEA_COSTO
    a=r['agregados']; q=a['ton_mineral']
    lineas=[(NOMBRE_LINEA_COSTO[k],v) for k,v in a['costos_variables'].items()]
    lineas += [('Fijos equipos',a['costo_fijo_equipos']),('Fijos mina',a['costo_fijo_mina']),('TOTAL',a['costo_total'])]
    return [(n,v,v*dias,v/q if q>0 else None) for n,v in lineas]
