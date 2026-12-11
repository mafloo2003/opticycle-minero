import pytest
import sustentacion as s
from datos_mina import datos_ejemplo

def test_cierre_costos():
    d=datos_ejemplo(); _,a,b,filas=s.comparar(d,{('parametros','costo_transporte_usd_t'):5},'toneladas')
    for r in (a,b):
        rows=s.costos(r,d['parametros']['dias_mes'])
        assert sum(x[1] for x in rows[:-1])==pytest.approx(rows[-1][1])
        assert rows[-1][2]==pytest.approx(rows[-1][1]*26)
    assert dict((x[0],x[3]) for x in filas)['Costo total (S/día)']>0

def test_costo_sin_mineral():
    r={'agregados':{'ton_mineral':0,'costos_variables':{},'costo_fijo_equipos':2,'costo_fijo_mina':3,'costo_total':5}}
    assert s.costos(r,26)[-1]==('TOTAL',5,130,None)
