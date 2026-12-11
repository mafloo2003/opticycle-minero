"""V1.3 - interfaz: indicadores nuevos, pestañas nuevas, estado de parámetros, factibilidad y autotest."""
import pytest

tk = pytest.importorskip("tkinter")


@pytest.fixture
def ventana():
    import app
    try:
        w = app.App()
    except tk.TclError as e:
        pytest.skip(f"sin pantalla: {e}")
    w.withdraw()
    yield w
    w.destroy()


def test_indicadores_y_pestanas_v13(ventana):
    for k in ("ton", "manip", "desm", "ley", "rec", "fino", "ingreso", "costo", "margen", "cunit", "estado", "cuello"):
        assert ventana.kpis[k].cget("text") not in ("", "-"), k
    assert ventana.kpis["cuello"].cget("text") == "Ocupación F2"
    nombres = [ventana.nb.tab(i, "text") for i in range(ventana.nb.index("end"))]
    assert any("Mineral y economía" in n for n in nombres) and any("Limitantes" in n for n in nombres)
    assert any("Trazabilidad" in n for n in nombres)
    assert "cierra" in ventana.txt_traza.get("1.0", "end")


def test_lectura_de_datos_conserva_columnas_v13(ventana):
    d = ventana.leer_datos_gui()
    assert d["frentes"][0]["dilucion_pct"] == 8 and "costo_mes_usd" in d["equipos"]["perforacion"]
    assert d["estado_parametros"]["precio_oro_usd_oz"]["estado"] == "Ficticio"


def test_marcar_validado_sin_fuente_se_rechaza(ventana, monkeypatch):
    import modelo
    fila = [m[0] for m in __import__("datos_mina").PARAM_META].index("precio_oro_usd_oz")
    filas = ventana.t_param.get_filas()
    filas[fila][4] = "Validado"
    ventana.t_param.set_filas(filas)
    with pytest.raises(modelo.ErrorDeValidacion):
        ventana.leer_datos_gui()


def test_verificar_factibilidad_informa(ventana, monkeypatch):
    import tkinter.messagebox as mb
    msgs = []
    for n in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(mb, n, lambda *a, _n=n, **k: msgs.append((_n, str(a[1]))))
    ventana.verificar_factibilidad()
    assert msgs and msgs[0][0] == "showinfo"


def test_autotest_escribe_informe(tmp_path):
    import app
    ruta = tmp_path / "a.txt"
    assert app.autotest(str(ruta), con_gui=False) == 0
    assert "RESULTADO: OK" in ruta.read_text(encoding="utf-8")
