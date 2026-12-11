import pytest
from datos_mina import datos_ejemplo
import sustentacion as s
import modelo
from copy import deepcopy

@pytest.mark.parametrize('ruta,factor',[(('frentes',0,'alto_m'),1.1),(('frentes',0,'ley_au_gt'),1.1),(('equipos','perforacion','n'),1.5),(('frentes',0,'distancia_m'),1.2),(('parametros','precio_oro_usd_oz'),1.1)])
def test_sensibilidad(ruta,factor):
    d=datos_ejemplo(); original=deepcopy(d); v=s.valor(d,ruta)*factor
    nuevo,a,b,filas=s.comparar(d,{ruta:v},'toneladas')
    assert d==original and s.valor(nuevo,ruta)==v
    assert a['agregados']['balance_ok'] and b['agregados']['balance_ok']
    assert b['huella']!=a['huella']
    assert filas[0][3]==pytest.approx(b['ton_int']-a['ton_int'])

def test_proteccion():
    d=datos_ejemplo()
    with pytest.raises(ValueError): s.modificar(d,{('parametros','t_ventilacion_h'):0})
    with pytest.raises(modelo.ErrorDeValidacion): s.modificar(d,{('frentes',0,'alto_m'):-1})

def test_gui():
    import app
    w=app.App(); w.withdraw()
    try:
        w._sim_capturar(); w.sim_param.set('F1 | Altura de labor (m)'); w._sim_seleccion(); w.sim_valor.delete(0,'end'); w.sim_valor.insert(0,'4'); w._sim_agregar(); w._sim_comparar()
        assert w.sim_resultado is not None
        assert len(w.sim_tabla.get_filas())==23
        assert w.leer_datos_gui()['frentes'][0]['alto_m']==w.sim_base['frentes'][0]['alto_m']
        w._sim_limpiar(); assert w.sim_resultado is None
    finally: w.destroy()

@pytest.mark.parametrize('v',['nan','inf','-inf'])
def test_num_no_finito(v):
    from app import num
    with pytest.raises(ValueError): num(v,'prueba')
