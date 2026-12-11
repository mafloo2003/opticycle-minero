"""Pruebas de navegación y visualización añadidas sin cambiar el motor."""
import pytest
import tkinter as tk

@pytest.fixture
def ventana():
    import app
    try:
        w=app.App()
    except tk.TclError as e:
        pytest.skip(str(e))
    w.withdraw()
    yield w
    w.destroy()

def test_navegacion(ventana):
    for i,nombre,_ in ventana.nav_items:
        ventana.nav_buttons[i].invoke()
        ventana.update()
        assert ventana.nb.index(ventana.nb.select()) == i
        assert ventana.page_title.cget('text') == nombre

def test_grafico_margen_neto(ventana):
    ventana.cb_obj.current(1)
    ventana.correr_escenarios()
    assert ventana.esc_res
    ax=ventana.fig2.axes[0]
    assert ax.get_xlabel() == 'Margen neto (S/día)'
    assert [p.get_width() for p in ax.patches] == pytest.approx([e['margen_neto'] for e in ventana.esc_res][::-1])
    assert ventana.t_esc_res.get_filas()[0][4] == str(round(ventana.esc_res[0]['margen_neto']))

def test_columnas_economicas(ventana):
    ventana.cb_obj.current(1)
    ventana.correr_escenarios()
    filas = ventana.t_esc_res.get_filas()
    for fila, e in zip(filas, ventana.esc_res):
        assert fila[3] == str(round(e['contribucion_int']))
        assert fila[4] == str(round(e['margen_neto']))
    assert ventana.esc_res[1]['delta_pct'] < 0

def test_escenarios_base_cero_ui(ventana):
    from datos_mina import datos_ejemplo
    d = datos_ejemplo()
    for f in d['frentes']:
        f['ley_au_gt'] = 0.01
    ventana.poner_datos_gui(d)
    ventana.cb_obj.current(0)
    ventana.correr_escenarios()
    assert ventana.esc_res[0]['delta_pct'] is None
    assert ventana.t_esc_res.get_filas()[0][6] == 'n/d'
