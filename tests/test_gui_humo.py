"""Prueba de humo de la interfaz (se omite si no hay pantalla; ejecutar con xvfb-run en servidores)."""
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


def _dialogos(monkeypatch):
    import tkinter.messagebox as mb
    avisos = []
    for n in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(mb, n, lambda *a, _n=n, **k: avisos.append((_n, a[0], str(a[1]))))
    return avisos


def test_resultados_iniciales_vigentes(ventana):
    assert ventana.res is not None and ventana.res["solver"]["optima"]
    assert ventana.kpis["estado"].cget("text") == "ÓPTIMO PROBADO"
    assert not ventana.btn_export.instate(["disabled"])


def test_editar_un_dato_invalida_y_bloquea_la_exportacion(ventana, monkeypatch):
    avisos = _dialogos(monkeypatch)
    iid = ventana.t_eq.tree.get_children()[0]
    ventana.t_eq.tree.set(iid, "n", "3")
    ventana.t_eq._cambio()
    assert ventana.res is None and ventana.esc_res is None
    assert ventana.kpis["ton"].cget("text") == "-" and ventana.btn_export.instate(["disabled"])
    assert "INVALIDADOS" in ventana.lbl_vigencia.cget("text")
    ventana.exportar()
    assert avisos and avisos[-1][1] == "Resultados desactualizados"


def test_cambiar_el_objetivo_invalida(ventana):
    ventana.cb_obj.current(1)
    ventana.cb_obj.event_generate("<<ComboboxSelected>>")
    assert ventana.res is None


def test_datos_invalidos_no_se_resuelven(ventana, monkeypatch):
    avisos = _dialogos(monkeypatch)
    iid = ventana.t_eq.tree.get_children()[0]
    ventana.t_eq.tree.set(iid, "n", "2.5")
    ventana.t_eq._cambio()                                   # lo que dispara el editor de celdas
    ventana.resolver()
    assert avisos[-1][0] == "showerror" and "entero" in avisos[-1][2] and ventana.res is None


def test_escenario_con_multiplicador_negativo_se_rechaza(ventana, monkeypatch):
    avisos = _dialogos(monkeypatch)
    ventana.t_esc.agregar(["Malo", 0, 0, 0, 0, 0, 0, 0, 1, -1, 1])
    ventana.correr_escenarios()
    assert avisos[-1][0] == "showerror" and ventana.esc_res is None
