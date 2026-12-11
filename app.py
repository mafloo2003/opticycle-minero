"""
app.py   (V1.3)
===============
Optimizador del Ciclo de Operaciones Mineras - Mina subterránea ficticia "Cerro Alto"
Interfaz gráfica (tkinter) + modelo de programación lineal entera (scipy / HiGHS).

Ejecutar:  python app.py

V1.3: indicadores de mineral, desmonte, leyes, recuperaciones, costos y margen; pestañas de economía, limitantes
conjuntos y trazabilidad de cálculos; metas de desarrollo con diagnóstico de factibilidad; estado de cada parámetro
(Ficticio / Validado) y mínimos técnicos de seguridad. Modo «--autotest» para verificar el ejecutable.

V1.2: resultados invalidados al cambiar datos u objetivo, exportación solo de resultados vigentes,
estado del solucionador (cota y brecha), flota de scoops con desglose, escenarios sin reducción de
tiempos de seguridad.
"""
import math
from pathlib import Path
from PIL import Image, ImageTk
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

import excel_io
import modelo
import sustentacion
from datos_mina import (ALCANCE_MODELO, CAT_IMPRODUCTIVO, CAT_MINIMO, CAT_SEGURIDAD, CAT_TECNICO, ESTADO_FICTICIO,
                        ESTADOS_PARAM, ETAPAS, LINEAS_COSTO, NOMBRE_ETAPA, NOMBRE_LINEA_COSTO, PARAM_META, TIPOS_LABOR,
                        datos_ejemplo)

OBJ_TXT = {"Maximizar toneladas por día": "toneladas",
           "Maximizar margen (S/ por día)": "margen"}
COLOR_OK, COLOR_MED, COLOR_ALTO = "#69C6AE", "#E1AE58", "#E58B80"
AZUL = "#E0EBF3"
BG, PAPER, INK, MUTED, ACCENT, NAV = "#14212C", "#1E303E", "#E0EBF3", "#A8BECE", "#356F91", "#101B25"
VERSION = "V1.5.1"


def num(valor, nombre):
    """Convierte texto a número (entero si corresponde) con un mensaje de error claro."""
    try:
        v = float(str(valor).replace(",", "."))
    except ValueError:
        raise ValueError(f"'{nombre}' debe ser un número (se encontró '{valor}').")
    if not math.isfinite(v):
        raise ValueError(f"{nombre}: debe ser un número finito.")
    return int(v) if v.is_integer() and abs(v) < 1e15 else v


# ---------------------------------------------------------------------------
# Tabla editable (doble clic sobre una celda para modificarla)
# ---------------------------------------------------------------------------
class TablaEditable(ttk.Frame):
    def __init__(self, master, columnas, height=8, on_change=None):
        """columnas: lista de dict(id, titulo, ancho, editable, numerico, opciones).

        on_change: función sin argumentos que se llama cuando el USUARIO modifica la tabla.
        """
        super().__init__(master)
        self.columnas = columnas
        self.on_change = on_change
        ids = [c["id"] for c in columnas]
        self.tree = ttk.Treeview(self, columns=ids, show="headings", height=height, selectmode="browse")
        for c in columnas:
            self.tree.heading(c["id"], text=c["titulo"])
            self.tree.column(c["id"], width=c.get("ancho", 100), minwidth=50,
                             anchor="w" if not c.get("numerico") else "center")
        sy = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        sx = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.tree.tag_configure("par", background="#253846")
        self.tree.tag_configure("alerta", background="#593B36")
        self.tree.tag_configure("fijo", background="#51452E")
        self.tree.bind("<Double-1>", self._editar)
        self._entry = None

    # -- datos ---------------------------------------------------------------
    def set_filas(self, filas, alertas=(), fijos=()):
        self.tree.delete(*self.tree.get_children())
        for i, fila in enumerate(filas):
            tags = ["par"] if i % 2 else []
            if i in fijos:
                tags = ["fijo"]
            if i in alertas:
                tags = ["alerta"]
            self.tree.insert("", "end", values=[self._fmt(v) for v in fila], tags=tags)

    @staticmethod
    def _fmt(v):
        if isinstance(v, float):
            return f"{v:.10g}"
        return v

    def get_filas(self):
        return [list(self.tree.item(i, "values")) for i in self.tree.get_children()]

    def _cambio(self):
        if self.on_change:
            self.on_change()

    def agregar(self, valores):
        self.tree.insert("", "end", values=valores)
        self._cambio()

    def eliminar_seleccion(self):
        sel = self.tree.selection()
        for i in sel:
            self.tree.delete(i)
        if sel:
            self._cambio()

    # -- edición -------------------------------------------------------------
    def _cerrar(self):
        if self._entry is not None:
            self._entry.destroy()
            self._entry = None

    def _editar(self, ev):
        if self.tree.identify("region", ev.x, ev.y) != "cell":
            return
        iid = self.tree.identify_row(ev.y)
        idx = int(self.tree.identify_column(ev.x)[1:]) - 1
        col = self.columnas[idx]
        if not col.get("editable"):
            return
        self._cerrar()
        actual = self.tree.set(iid, col["id"])
        if col.get("opciones"):                      # columna de opciones: alterna el valor con doble clic
            ops = list(col["opciones"])
            nuevo = ops[(ops.index(actual) + 1) % len(ops)] if actual in ops else ops[0]
            self.tree.set(iid, col["id"], nuevo)
            self._cambio()
            return
        x, y, w, h = self.tree.bbox(iid, col["id"])
        e = ttk.Entry(self.tree, justify="center" if col.get("numerico") else "left")
        e.insert(0, actual)
        e.select_range(0, "end")
        e.place(x=x, y=y, width=w, height=h)
        e.focus_set()
        self._entry = e

        def guardar(_ev=None):
            if self._entry is None:
                return
            nuevo = e.get().strip()
            if col.get("numerico"):
                try:
                    float(nuevo.replace(",", "."))
                except ValueError:
                    self.bell()
                    self._cerrar()
                    return
            self._cerrar()
            if nuevo != actual:
                self.tree.set(iid, col["id"], nuevo)
                self._cambio()

        e.bind("<Return>", guardar)
        e.bind("<FocusOut>", guardar)
        e.bind("<Escape>", lambda _e: self._cerrar())


# ---------------------------------------------------------------------------
# Aplicación principal
# ---------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Optimizador del Ciclo de Operaciones Mineras {VERSION}  |  Mina Cerro Alto (ficticia)")
        self.geometry(f"{min(1500, self.winfo_screenwidth()-40)}x{min(950, self.winfo_screenheight()-90)}")
        self.minsize(1024, 650)
        self.configure(bg=BG)
        self.res = None            # resultados vigentes (o None)
        self.esc_res = None        # escenarios vigentes (o None)
        self.datos = None

        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=BG, foreground=INK, font=("Segoe UI", 10))
        st.configure("TFrame", background=BG)
        st.configure("TEntry", fieldbackground=PAPER, foreground=INK, insertcolor=INK)
        st.configure("TCombobox", fieldbackground=PAPER, foreground=INK, arrowcolor=INK)
        st.map("TCombobox", fieldbackground=[("readonly", PAPER)], foreground=[("readonly", INK)])
        self.option_add("*TCombobox*Listbox.background", PAPER)
        self.option_add("*TCombobox*Listbox.foreground", INK)
        st.configure("TLabel", background=BG, foreground=INK)
        st.configure("TButton", padding=(10, 6), background=PAPER, bordercolor="#405565", relief="flat")
        st.map("TButton", background=[("active", "#355065"), ("disabled", "#293946")], foreground=[("disabled", "#8696A3")])
        st.configure("Accion.TButton", background=ACCENT, foreground="white", font=("Segoe UI", 10, "bold"), padding=(12, 8), bordercolor=ACCENT)
        st.map("Accion.TButton", background=[("active", "#086673"), ("disabled", "#809EA3")], foreground=[("disabled", "white")])
        st.configure("Treeview", rowheight=27, font=("Segoe UI", 9), background=PAPER, fieldbackground=PAPER, foreground=INK, bordercolor="#405565", lightcolor=PAPER, darkcolor=PAPER)
        st.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#304657", foreground=INK, relief="flat", padding=(5, 7))
        st.map("Treeview.Heading", background=[("active", "#3A566B")])
        st.map("Treeview", background=[("selected", "#3D627A")], foreground=[("selected", INK)])
        st.configure("KPI.TLabel", font=("Segoe UI", 19, "bold"), foreground=INK, background=PAPER)
        st.configure("KPIs.TLabel", font=("Segoe UI", 12, "bold"), foreground=ACCENT, background=PAPER)
        st.configure("KPIt.TLabel", font=("Segoe UI", 9), foreground=MUTED, background=PAPER)
        st.configure("Card.TFrame", background=PAPER)
        st.configure("Nav.TNotebook", background=BG, borderwidth=0, tabmargins=0)
        st.layout("Nav.TNotebook.Tab", [])
        st.configure("TPanedwindow", background=BG, sashrelief="flat")
        matplotlib.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9,
            "figure.facecolor": PAPER, "axes.facecolor": PAPER, "axes.edgecolor": "#405565",
            "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
            "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
            "axes.grid": True, "grid.color": "#344957", "grid.linewidth": .7, "axes.axisbelow": True})
        self._barra_superior()
        self.workspace = ttk.Frame(self)
        self.workspace.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(self.workspace, bg=NAV, width=190)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.main = ttk.Frame(self.workspace, padding=(16, 10, 16, 8))
        self.main.pack(side="left", fill="both", expand=True)
        self.page_title = ttk.Label(self.main, font=("Segoe UI", 19, "bold"))
        self.page_title.pack(anchor="w", pady=(0, 2))
        self.page_sub = ttk.Label(self.main, foreground=MUTED, font=("Segoe UI", 9))
        self.page_sub.pack(anchor="w", pady=(0, 8))
        self.nb = ttk.Notebook(self.main, style="Nav.TNotebook")
        self.nb.pack(fill="both", expand=True)
        self._tab_datos()
        self._tab_frentes()
        self._tab_equipos()
        self._tab_resultados()
        self._tab_economia()
        self._tab_limitantes()
        self._tab_traza()
        self._tab_escenarios()
        self._tab_modelo()
        self._tab_personalizado()
        self._navegacion()
        self.cargar_ejemplo(resolver=True)
        self._sim_capturar()          # el simulador arranca ya con la base actual capturada
        self.nb.select(3)
        self._sincronizar_nav()

    # ------------------------------------------------------------------ barra
    def _imagen(self, nombre, size):
        im = Image.open(Path(__file__).resolve().parent / "assets" / (nombre + ".png"))
        im.thumbnail(size, Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(im, master=self)

    def _barra_superior(self):
        top = tk.Frame(self, bg=NAV, padx=20, pady=12)
        top.pack(fill="x")
        tk.Label(top, text="OPTICYCLE MINERO  |  Optimizador del ciclo de operaciones mineras\nInvestigación de operaciones · Mina ficticia Cerro Alto", justify="left", bg=NAV, fg="white", font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Label(top, text=f"PLANIFICACIÓN MENSUAL   •   {VERSION}  |  UI", bg=NAV, fg="#B6CFDA", font=("Segoe UI", 9)).pack(side="right")
        barra = ttk.Frame(self, padding=(16, 9, 16, 6))
        barra.pack(fill="x")
        ttk.Label(barra, text="Objetivo", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.cb_obj = ttk.Combobox(barra, values=list(OBJ_TXT), state="readonly", width=30)
        self.cb_obj.current(0)
        self.cb_obj.pack(side="left", padx=8)
        self.cb_obj.bind("<<ComboboxSelected>>", lambda _e: self._invalidar("cambió la función objetivo"))
        ttk.Button(barra, text="▶  RESOLVER MODELO", style="Accion.TButton", command=self.resolver).pack(side="left", padx=5)
        acciones = ttk.Frame(self, padding=(16, 0, 16, 8))
        acciones.pack(fill="x")
        ttk.Button(acciones, text="Datos de ejemplo", command=lambda: self.cargar_ejemplo(True)).pack(side="left", padx=(0, 5))
        ttk.Button(acciones, text="Importar Excel…", command=self.importar).pack(side="left", padx=5)
        self.btn_export = ttk.Button(acciones, text="Exportar resultados…", command=self.exportar)
        self.btn_export.pack(side="left", padx=5)
        ttk.Button(acciones, text="Guardar base de datos…", command=self.guardar_bd).pack(side="left", padx=5)
        ttk.Label(acciones, text="CASO FICTICIO", foreground=MUTED, font=("Segoe UI", 9, "bold")).pack(side="right")

    def _navegacion(self):
        self.nav_items = [(3,"Resultados","Plan óptimo y desempeño operativo"),
            (4,"Mineral y economía","Balance de masas, metal y costos"),
            (5,"Limitantes y desarrollo","Restricciones y metas de avance"),
            (7,"Escenarios","Comparación de alternativas operativas"),
            (9,"Simulador personalizado","Prueba de sensibilidad sin alterar la base"),
            (0,"Parámetros generales","Datos de entrada y mínimos técnicos"),
            (1,"Frentes de trabajo","Geometría, reservas y metas"),
            (2,"Equipos y recursos","Flota, capacidad y costos"),
            (6,"Trazabilidad","Detalle de fórmulas y resultados"),
            (8,"Modelo matemático","Formulación, restricciones y supuestos")]
        self.nav_buttons = {}
        for j,(idx,nombre,sub) in enumerate(self.nav_items):
            if j in (0,5,8):
                tk.Label(self.sidebar, text={0:"ANÁLISIS",5:"CONFIGURACIÓN",8:"DOCUMENTACIÓN"}[j], bg=NAV, fg="#91B1C0", font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", padx=14, pady=(10,3))
            btn = tk.Button(self.sidebar, text=nombre, command=lambda i=idx:self.nb.select(i), anchor="w", padx=12, pady=5, bd=0, highlightthickness=0, relief="flat", bg=NAV, fg="#E0EBF0", activebackground="#245269", activeforeground="white", font=("Segoe UI", 10), cursor="hand2")
            btn.pack(fill="x", padx=5, pady=1)
            self.nav_buttons[idx]=btn
        tk.Label(self.sidebar, text="Mina ficticia\nInvest. de operaciones", bg=NAV, fg="#91B1C0", justify="left", anchor="w", font=("Segoe UI", 8)).pack(side="bottom", fill="x", padx=14, pady=12)
        self.nb.bind("<<NotebookTabChanged>>", self._sincronizar_nav)
        self._sincronizar_nav()

    def _sincronizar_nav(self, _event=None):
        idx=self.nb.index(self.nb.select())
        for i,nombre,sub in self.nav_items:
            self.nav_buttons[i].configure(bg=ACCENT if i==idx else NAV, fg="white" if i==idx else "#E0EBF0")
            if i==idx:
                self.page_title.configure(text=nombre)
                self.page_sub.configure(text=sub + "  •  Planificación agregada; no es un cronograma por guardias.")

    def _pagina_desplazable(self, titulo, alto):
        page=ttk.Frame(self.nb)
        self.nb.add(page, text=titulo)
        canvas=tk.Canvas(page, bg=BG, highlightthickness=0)
        scroll=ttk.Scrollbar(page, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner=ttk.Frame(canvas, padding=6)
        window=canvas.create_window((0,0), window=inner, anchor="nw")
        def ajustar(event):
            canvas.itemconfigure(window,width=event.width,height=max(alto,event.height))
            canvas.configure(scrollregion=(0,0,event.width,max(alto,event.height)))
        canvas.bind("<Configure>", ajustar)
        def rueda(event):
            canvas.yview_scroll(-1 if (getattr(event, "delta", 0)>0 or getattr(event, "num", 0)==4) else 1,"units")
            return "break"
        for widget in (canvas, inner):
            widget.bind("<MouseWheel>", rueda)
            widget.bind("<Button-4>", rueda)
            widget.bind("<Button-5>", rueda)
        return inner

    # ------------------------------------------------------------------ pestañas de datos
    def _tab_datos(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="1. Parámetros generales")
        ttk.Label(f, text="Doble clic en un valor para editarlo. Filas en naranja = tiempos de SEGURIDAD, TÉCNICOS y sus MÍNIMOS "
                          "configurables: los escenarios de mejora NO pueden reducirlos y ningún tiempo puede quedar por debajo de su "
                          "mínimo. «Estado»: doble clic alterna Ficticio / Validado (Validado exige indicar la Fuente).",
                  foreground=MUTED, wraplength=940).pack(anchor="w")
        self.t_param = TablaEditable(f, [
            dict(id="c", titulo="Categoría", ancho=170),
            dict(id="d", titulo="Parámetro", ancho=560),
            dict(id="v", titulo="Valor", ancho=90, editable=True, numerico=True),
            dict(id="u", titulo="Unidad", ancho=100),
            dict(id="e", titulo="Estado", ancho=80, editable=True, opciones=ESTADOS_PARAM),
            dict(id="f", titulo="Fuente (norma, estudio, medición)", ancho=300, editable=True)],
            height=19, on_change=self._datos_cambiaron)
        self.t_param.pack(fill="both", expand=True, pady=6)

    def _tab_frentes(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="2. Frentes de trabajo")
        ttk.Label(f, text="Frentes (tajos, galerías, cruceros). Doble clic para editar; en «Tipo de labor» el doble clic alterna "
                          "entre Corte y relleno / Desarrollo (distinta secuencia del ciclo).",
                  foreground=MUTED).pack(anchor="w")
        cols = [("id", "ID", 45, False, False), ("nombre", "Frente", 200, True, False),
                ("tipo_labor", "Tipo de labor", 115, True, False), ("ancho_m", "Ancho (m)", 65, True, True),
                ("alto_m", "Alto (m)", 60, True, True), ("long_taladro_m", "Long. taladro", 85, True, True),
                ("n_taladros", "N° taladros", 80, True, True), ("eficiencia_avance", "Efic. avance", 80, True, True),
                ("densidad_t_m3", "Dens. t/m³", 75, True, True), ("ley_au_gt", "Ley g/t", 65, True, True),
                ("distancia_m", "Dist. ore pass", 90, True, True), ("dist_scoop_m", "Acarreo scoop", 90, True, True),
                ("ratio_relleno", "Ratio relleno", 85, True, True), ("disparos_max", "Máx. disp./día", 90, True, True),
                ("dilucion_pct", "Dilución %", 75, True, True), ("recuperacion_minera_pct", "Rec. minera %", 90, True, True),
                ("avance_min_m_mes", "Avance mín. m/mes", 110, True, True), ("reserva_mineral_t", "Reserva t", 80, True, True),
                ("limite_explotacion_pct", "Límite explot. %", 100, True, True)]
        self.t_fr = TablaEditable(f, [dict(id=a, titulo=b, ancho=c, editable=d, numerico=e,
                                           opciones=TIPOS_LABOR if a == "tipo_labor" else None)
                                      for a, b, c, d, e in cols], height=10, on_change=self._datos_cambiaron)
        self.t_fr.pack(fill="both", expand=True, pady=6)
        bt = ttk.Frame(f)
        bt.pack(anchor="w")
        ttk.Button(bt, text="Agregar frente", command=self._add_frente).pack(side="left", padx=3)
        ttk.Button(bt, text="Eliminar frente seleccionado", command=self.t_fr.eliminar_seleccion).pack(side="left", padx=3)
        ttk.Button(bt, text="Verificar factibilidad de las metas de desarrollo",
                   command=self.verificar_factibilidad).pack(side="left", padx=12)
        ttk.Label(f, text="Dilución = desmonte / (mineral + desmonte). Recuperación minera ≠ recuperación metalúrgica (planta). "
                          "Avance mínimo (m/mes) fija un número mínimo de disparos; reserva y límite de explotación fijan el máximo. "
                          "Si la ley diluida de un frente queda bajo la ley de corte, todo su material se trata como desmonte.",
                  foreground=MUTED, wraplength=940).pack(anchor="w", pady=4)

    def _add_frente(self):
        existentes = {r[0] for r in self.t_fr.get_filas()}
        n = len(existentes) + 1
        while f"F{n}" in existentes:
            n += 1
        self.t_fr.agregar([f"F{n}", f"Nuevo frente {n}", TIPOS_LABOR[0], 3.5, 3.5, 3.5, 42, 0.9, 2.9, 4.0, 500, 150, 0.8, 2,
                             8.0, 95.0, 0.0, 20000.0, 100.0])

    def _tab_equipos(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="3. Equipos y recursos")
        ttk.Label(f, text="Recursos por etapa. N° de unidades ENTERO. DF = disponibilidad física, UT = utilización (fracciones). "
                          "Capacidad = N · horas/día · DF · UT. Carguío: el rendimiento es la CAPACIDAD DE CUCHARA (t).",
                  foreground=MUTED, wraplength=940).pack(anchor="w")
        self.t_eq = TablaEditable(f, [
            dict(id="e", titulo="Etapa", ancho=110),
            dict(id="eq", titulo="Equipo / recurso", ancho=330, editable=True),
            dict(id="n", titulo="N° unidades", ancho=90, editable=True, numerico=True),
            dict(id="df", titulo="DF", ancho=80, editable=True, numerico=True),
            dict(id="ut", titulo="UT", ancho=80, editable=True, numerico=True),
            dict(id="r", titulo="Rendimiento", ancho=100, editable=True, numerico=True),
            dict(id="u", titulo="Unidad", ancho=110),
            dict(id="cm", titulo="Costo mensual por unidad (S/)", ancho=190, editable=True, numerico=True)],
            height=8, on_change=self._datos_cambiaron)
        self.t_eq.pack(fill="x", pady=6)
        self.lbl_cap = ttk.Label(f, text="", font=("Consolas", 10), justify="left")
        self.lbl_cap.pack(anchor="w", pady=8)
        ttk.Button(f, text="Calcular capacidades", command=self._mostrar_capacidades).pack(anchor="w")

    def _mostrar_capacidades(self):
        try:
            d = self.leer_datos_gui()
            co = modelo.coeficientes(d)
        except modelo.ErrorDeValidacion as e:
            messagebox.showerror("Datos inválidos", str(e)); return
        txt = f"Horas efectivas por día (H) = {co['H']:.1f} h\n\nCapacidad por etapa (horas-equipo/día):\n"
        for et in ETAPAS:
            nota = "  (comparte la flota de scoops)" if et == "limpieza" and co["scoop_limpia"] else ""
            txt += f"  {NOMBRE_ETAPA[et]:<12s} {co['cap_h'][et]:7.2f} h/día{nota}\n"
        self.lbl_cap.config(text=txt)

    # ------------------------------------------------------------------ resultados
    def _tab_resultados(self):
        f = self._pagina_desplazable("4. Resultados", 1180)
        self.lbl_vigencia = tk.Label(f, text="", font=("Segoe UI", 9, "bold"), anchor="w", padx=8, pady=3)
        self.lbl_vigencia.pack(fill="x", pady=(0, 4))
        self.lbl_vigencia.configure(justify="left")
        self.lbl_avisos = tk.Label(f, text="", font=("Segoe UI", 8), anchor="w", justify="left", padx=8, pady=2,
                                   wraplength=940, bg="#FCEBD0", fg="#7A4B00")
        self.lbl_avisos.pack(fill="x", pady=(0, 4))
        for lbl in (self.lbl_vigencia, self.lbl_avisos):
            lbl.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(200,e.width-24)))
        ciclo = ttk.Frame(f)
        ciclo.pack(fill="x", pady=(0,8))
        self.ciclo_imgs = {}; self.ciclo_labels = {}
        for i, et in enumerate(("perforacion","voladura","limpieza","carguio","transporte","relleno")):
            ciclo.columnconfigure(i, weight=1, uniform="ciclo")
            panel = ttk.Frame(ciclo, style="Card.TFrame", padding=3)
            panel.grid(row=0,column=i,sticky="nsew",padx=2)
            self.ciclo_imgs[et] = self._imagen(et,(115,72))
            ttk.Label(panel,image=self.ciclo_imgs[et],style="KPIt.TLabel").pack()
            ttk.Label(panel,text=NOMBRE_ETAPA[et],style="KPIt.TLabel").pack()
            self.ciclo_labels[et] = ttk.Label(panel,text="—",style="KPIs.TLabel")
            self.ciclo_labels[et].pack()
        kp = ttk.Frame(f)
        kp.pack(fill="x", pady=(0, 4))
        self.kpis = {}
        tarjetas = [("ton", "Mineral aprovechable (t/día)", "KPI.TLabel"), ("manip", "Material manipulado (t/día)", "KPI.TLabel"),
                    ("desm", "Desmonte (t/día)", "KPI.TLabel"), ("ley", "Ley diluida (g/t)", "KPI.TLabel"),
                    ("rec", "Recuperación minera / metalúrgica", "KPIs.TLabel"), ("fino", "Fino recuperado (oz/día)", "KPI.TLabel"),
                    ("ingreso", "Ingresos (S/día)", "KPI.TLabel"), ("costo", "Costo total (S/día)", "KPI.TLabel"),
                    ("margen", "Margen neto (S/día)", "KPI.TLabel"), ("cunit", "Costo por t de mineral (S/t)", "KPI.TLabel"),
                    ("estado", "Estado del solucionador", "KPIs.TLabel"), ("cuello", "Limitante principal", "KPIs.TLabel")]
        for i, (k, t, est) in enumerate(tarjetas):
            c = ttk.Frame(kp, padding=(12, 9), style="Card.TFrame")
            c.grid(row=i // 4, column=i % 4, padx=4, pady=2, sticky="nsew")
            kp.columnconfigure(i % 4, weight=1, uniform="kpi")
            etiqueta = ttk.Label(c, text=t, style="KPIt.TLabel", wraplength=185)
            etiqueta.pack(fill="x")
            self.kpis[k] = ttk.Label(c, text="-", style=est, wraplength=205)
            self.kpis[k].pack(fill="x")
            def ajustar_tarjeta(e, a=etiqueta, v=self.kpis[k]):
                ancho=max(80,e.width-24)
                a.configure(wraplength=ancho)
                v.configure(wraplength=ancho)
            c.bind("<Configure>", ajustar_tarjeta)
        self.lbl_solver = ttk.Label(f, text="", font=("Consolas", 9), foreground="#B7CBD8", wraplength=940, justify="left")
        self.lbl_solver.pack(fill="x", padx=6)
        self.lbl_scoops = ttk.Label(f, text="", font=("Consolas", 9), foreground="#B7CBD8", wraplength=940, justify="left")
        self.lbl_scoops.pack(fill="x", padx=6, pady=(0, 4))
        for lbl in (self.lbl_solver, self.lbl_scoops):
            lbl.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(200,e.width-12)))

        cuerpo = ttk.PanedWindow(f, orient="horizontal")
        cuerpo.pack(fill="both", expand=True)
        izq, der = ttk.Frame(cuerpo), ttk.Frame(cuerpo)
        cuerpo.add(izq, weight=4)
        cuerpo.add(der, weight=2)

        ttk.Label(izq, text="Plan óptimo por frente", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.t_plan = TablaEditable(izq, [
            dict(id="id", titulo="ID", ancho=34), dict(id="n", titulo="Frente", ancho=150),
            dict(id="tl", titulo="Labor", ancho=95),
            dict(id="cl", titulo="Clase", ancho=65),
            dict(id="dm", titulo="Disp./mes", ancho=62, numerico=True),
            dict(id="lu", titulo="Mín–Máx", ancho=62, numerico=True),
            dict(id="av", titulo="Avance m/mes", ancho=78, numerico=True),
            dict(id="t", titulo="Mineral t/d", ancho=72, numerico=True),
            dict(id="ds", titulo="Desm. t/d", ancho=64, numerico=True),
            dict(id="ly", titulo="Ley dil.", ancho=55, numerico=True),
            dict(id="m", titulo="Contrib. S/d", ancho=115, numerico=True)], height=5)
        self.t_plan.pack(fill="x", pady=(0, 10))
        ttk.Label(izq, text="Uso de recursos, restricciones activas y precios sombra (solo relajación continua)",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.t_rest = TablaEditable(izq, [
            dict(id="r", titulo="Restricción", ancho=115),
            dict(id="c", titulo="Capac. h/día", ancho=75, numerico=True),
            dict(id="u", titulo="Uso h/día", ancho=65, numerico=True),
            dict(id="pe", titulo="Uso entero", ancho=70, numerico=True),
            dict(id="pl", titulo="Uso continuo", ancho=75, numerico=True),
            dict(id="al", titulo="Activa LP", ancho=65, numerico=True),
            dict(id="ai", titulo="Activa entera", ancho=80, numerico=True),
            dict(id="s", titulo="Precio sombra", ancho=80, numerico=True)], height=10)
        self.t_rest.pack(fill="x", pady=(0, 10))
        ttk.Label(izq, text="Análisis y recomendaciones", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.txt_rec = ScrolledText(izq, height=7, wrap="word", font=("Segoe UI", 10), bg=PAPER, fg=INK, padx=10, pady=8, relief="flat")
        self.txt_rec.pack(fill="both", expand=True)

        self.fig = Figure(figsize=(5.0, 6.2), dpi=100, constrained_layout=True)
        self.cv = FigureCanvasTkAgg(self.fig, master=der)
        self.cv.get_tk_widget().pack(fill="both", expand=True)

    def _dibujar_resultados(self):
        r = self.res
        self.fig.clear()
        ax1, ax2 = self.fig.subplots(2, 1)
        etapas = [x for x in r["restricciones"] if x["tipo"] == "etapa"]
        nombres = [("Limpieza (scoop)" if x["comparte_scoop"] and x["nombre"] == "Limpieza" else
                    "Carguío (scoop)" if x["comparte_scoop"] and x["nombre"] == "Carguío" else x["nombre"]) for x in etapas]
        util = [x["util_int"] * 100 for x in etapas]
        cols = [COLOR_ALTO if u >= 97 else COLOR_MED if u >= 80 else COLOR_OK for u in util]
        ax1.barh(nombres[::-1], util[::-1], color=cols[::-1])
        ax1.axvline(100, color="black", lw=1, ls="--")
        ax1.set_xlim(0, 118)
        ax1.set_xlabel("Utilización de la capacidad (%)")
        ax1.set_title("Utilización por etapa (plan entero)", fontsize=10, fontweight="bold")
        for i, u in enumerate(util[::-1]):
            ax1.text(u + 1.5, i, f"{u:.0f}%", va="center", fontsize=8)
        plan = r["plan"]
        ids = [p["id"] for p in plan]
        ax2.bar(ids, [p["ton_int"] for p in plan], color=ACCENT, label="Mineral aprovechable")
        ax2.bar(ids, [p["ton_desmonte_int"] for p in plan], bottom=[p["ton_int"] for p in plan], color="#A8BAC7",
                label="Desmonte (dilución + botadero)")
        ax2.set_ylabel("Toneladas por día")
        ax2.set_title("Material manipulado por frente", fontsize=10, fontweight="bold")
        ax2.legend(fontsize=7, loc="upper left")
        for i, p in enumerate(plan):
            ax2.text(i, p["ton_manip_int"], f"{p['ton_int']:.0f}", ha="center", va="bottom", fontsize=8)
        self.cv.draw_idle()

    def _limpiar_resultados(self):
        for lbl in self.ciclo_labels.values(): lbl.configure(text="—", foreground=MUTED)
        for k in self.kpis.values():
            k.config(text="-")
        self.t_plan.set_filas([])
        self.t_rest.set_filas([])
        self.lbl_avisos.config(text="")
        self.t_bal.set_filas([])
        self.t_costos.set_filas([])
        self.t_amp.set_filas([])
        self.t_lim.set_filas([])
        self.t_obl.set_filas([])
        self.lbl_lim.config(text="")
        for fg in (self.fig3, self.fig4):
            fg.clear()
        self.cv3.draw_idle()
        self.cv4.draw_idle()
        self.txt_traza.config(state="normal")
        self.txt_traza.delete("1.0", "end")
        self.txt_traza.config(state="disabled")
        self.lbl_solver.config(text="")
        self.lbl_scoops.config(text="")
        self.txt_rec.config(state="normal")
        self.txt_rec.delete("1.0", "end")
        self.txt_rec.config(state="disabled")
        self.fig.clear()
        self.cv.draw_idle()

    def _banner(self, texto, ok):
        self.lbl_vigencia.config(text=texto, bg="#DDF0E3" if ok else "#F9D9D5", fg="#14532D" if ok else "#7F1D1D")

    def mostrar_resultados(self):
        r = self.res
        sv, sc = r["solver"], r["scoops"]
        ag = r["agregados"]
        for et,lbl in self.ciclo_labels.items():
            rr=next((x for x in r["restricciones"] if x["nombre"]==NOMBRE_ETAPA[et]),None)
            lbl.configure(text=f"{rr['util_int']*100:.1f}% uso" if rr else "Compartido / n.d.", foreground=COLOR_MED if rr and rr["activa_int"] else INK)
        self.kpis["ton"].config(text=f"{r['ton_int']:,.1f}")
        self.kpis["manip"].config(text=f"{ag['ton_manipuladas']:,.1f}")
        self.kpis["desm"].config(text=f"{ag['ton_desmonte']:,.1f}")
        self.kpis["ley"].config(text=f"{ag['ley_diseno']:.2f} → {ag['ley_diluida']:.2f}")
        self.kpis["rec"].config(text=f"{ag['recuperacion_minera_pct']:.1f} % / {ag['recuperacion_metalurgica_pct']:.0f} %")
        self.kpis["fino"].config(text=f"{ag['fino_oz']:,.2f}")
        self.kpis["ingreso"].config(text=f"{ag['ingreso']:,.0f}")
        self.kpis["costo"].config(text=f"{ag['costo_total']:,.0f}")
        self.kpis["margen"].config(text=f"{ag['margen_neto']:,.0f}")
        self.kpis["cunit"].config(text=f"{ag['costo_usd_t_mineral']:,.1f}" if ag["ton_mineral"]>0 else "n/d")
        self.kpis["estado"].config(text="ÓPTIMO PROBADO" if sv["optima"] else "FACTIBLE · NO ÓPTIMO PROBADO",
                                   foreground=COLOR_OK if sv["optima"] else COLOR_ALTO)
        lim = r.get("limitantes")
        prin = lim["principal"] if lim else None
        self.kpis["cuello"].config(text=(f"{prin['nombre']}" if prin else "Ninguna restricción limita el objetivo"))
        self.lbl_avisos.config(text=("AVISOS SOBRE LOS DATOS:  " + "   |   ".join(r["advertencias"])) if r.get("advertencias") else "")
        un = "t/día" if r["objetivo"] == "toneladas" else "S/día de contribución"
        self.lbl_solver.config(text=(
            f"SOLVER: {sv['estado']} | factible: {'sí' if sv['factible'] else 'NO'} | restricciones verificadas: "
            f"{'sí' if sv['verificada'] else 'NO'} (viol. máx. {sv['max_violacion']:.1e}) | valor {sv['valor']:,.4f} {un} | "
            f"cota {sv['cota']:,.4f} | brecha {sv['brecha_abs']:.4g} ({sv['brecha_rel'] * 100:.4f} %) | "
            f"{sv['tiempo_s']:.2f} s"))
        if sc["comparte"]:
            self.lbl_scoops.config(text=(
                f"FLOTA DE SCOOPS: {sc['n']} unidad(es) | uso total {sc['uso_pct']:.1f} % de {sc['capacidad_h']:.2f} h/día = "
                f"carguío {sc['h_carguio']:.2f} h + limpieza {sc['h_limpieza']:.2f} h = {sc['h_total']:.2f} h | "
                f"masas: carguío {sc['ton_carguio']:,.1f} t + limpieza {sc['ton_limpieza']:,.1f} t = "
                f"{sc['ton_transportadas']:,.1f} t/día transportadas"))
        else:
            self.lbl_scoops.config(text=(
                f"FLOTA DE SCOOPS: {sc['n']} unidad(es) | carguío {sc['h_carguio']:.2f} h de {sc['capacidad_h']:.2f} h/día "
                f"({sc['uso_pct']:.1f} %) | limpieza con cuadrilla: {sc['h_limpieza_cuadrilla']:.2f} h/día"))
        self.t_plan.set_filas(
            [[p["id"], p["nombre"], p["tipo_labor"], p["clase"], p["d_mes"], f"{p['lb_mes']}–{p['ub_mes']}",
              f"{p['avance_m_mes']:.1f}" + (f" (≥{p['avance_min_m_mes']:g})" if p["avance_min_m_mes"] > 0 else ""),
              round(p["ton_int"], 1), round(p["ton_desmonte_int"], 1), round(p["ley_diluida"], 2), round(p["contribucion_int"])]
             for p in r["plan"]],
            alertas=[i for i, p in enumerate(r["plan"]) if not p["cumple_avance"]])
        filas, alertas, fijos = [], [], []
        for i, x in enumerate(r["restricciones"]):
            if x["activa_lp"]:
                alertas.append(i)
            elif x["util_int"] >= 0.97:
                fijos.append(i)
            filas.append([x["nombre"], round(x["capacidad"], 2), round(x["uso_int"], 2),
                          f"{x['util_int'] * 100:.1f}%", f"{x['util_lp'] * 100:.1f}%",
                          "SÍ" if x["activa_lp"] else "no", "SÍ" if x["activa_int"] else "no",
                          round(x["dual"], 2) if x["activa_lp"] else "-"])
        self.t_rest.set_filas(filas, alertas, fijos)
        self.txt_rec.config(state="normal")
        self.txt_rec.delete("1.0", "end")
        for t in r["recomendaciones"]:
            self.txt_rec.insert("end", "• " + t + "\n\n")
        self.txt_rec.config(state="disabled")
        self._dibujar_resultados()
        self._mostrar_economia()
        self._mostrar_limitantes()
        self.txt_traza.config(state="normal")
        self.txt_traza.delete("1.0", "end")
        self.txt_traza.insert("end", modelo.traza_calculo(self.datos, r))
        self.txt_traza.config(state="disabled")
        self._banner(f"RESULTADOS VIGENTES para los datos y la función objetivo actuales (huella {r['huella']}).", True)


    # ------------------------------------------------------------------ mineral y economía
    def _tab_economia(self):
        f = self._pagina_desplazable("5. Mineral y economía", 1500)
        cuerpo = ttk.PanedWindow(f, orient="horizontal")
        cuerpo.pack(fill="both", expand=True)
        izq, der = ttk.Frame(cuerpo), ttk.Frame(cuerpo)
        cuerpo.add(izq, weight=3)
        cuerpo.add(der, weight=2)
        ttk.Label(izq, text="Balance de masas y de contenido metálico (por día)", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.t_bal = TablaEditable(izq, [dict(id="c", titulo="Concepto", ancho=420), dict(id="v", titulo="Valor", ancho=110, numerico=True),
                                         dict(id="u", titulo="Unidad", ancho=80)], height=19)
        self.t_bal.pack(fill="x", pady=(0, 6))
        ttk.Label(izq,text="Costos del plan · S/ por día / mes / tonelada de mineral",font=("Segoe UI",10,"bold")).pack(anchor="w")
        self.t_costos=TablaEditable(izq,[dict(id=k,titulo=t,ancho=w) for k,t,w in [("c","Concepto",220),("d","S/día",100),("m","S/mes",110),("u","S/t mineral",105)]],height=12)
        self.t_costos.pack(fill="x",pady=5)
        ttk.Label(izq, text="Comparación de ampliaciones de flota (plan re-optimizado; costos por día operativo)",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.t_amp = TablaEditable(izq, [
            dict(id="n", titulo="Ampliación", ancho=190), dict(id="dm", titulo="Δ mineral t/d", ancho=85, numerico=True),
            dict(id="ci", titulo="Δ ingresos", ancho=80, numerico=True), dict(id="ca", titulo="Costo adicional", ancho=95, numerico=True),
            dict(id="mi", titulo="Margen increm.", ancho=95, numerico=True), dict(id="ct", titulo="S/t adic.", ancho=75, numerico=True),
            dict(id="s", titulo="Solver", ancho=70)], height=8)
        self.t_amp.pack(fill="x")
        self.lbl_amp = ttk.Label(izq, text="Costo adicional = Δ costos variables + Δ costo mensual de los equipos agregados. "
                                           "Margen incremental = Δ ingresos − costo adicional. El costo general por tonelada solo cubre lo "
                                           "no desglosado: ninguna línea se cuenta dos veces.", foreground=MUTED, wraplength=760)
        self.lbl_amp.pack(anchor="w", pady=4)
        self.fig3 = Figure(figsize=(4.8, 6.0), dpi=100, constrained_layout=True)
        self.cv3 = FigureCanvasTkAgg(self.fig3, master=der)
        self.cv3.get_tk_widget().pack(fill="both", expand=True)

    def _mostrar_economia(self):
        r = self.res
        ag = r["agregados"]
        b = [("Material de diseño in situ del mineral", ag["ton_insitu_mineral"], "t/día"),
             ("Mineral recuperado (recuperación minera)", ag["ton_mineral"], "t/día"),
             ("Desmonte de dilución", ag["ton_desmonte_dilucion"], "t/día"),
             ("Desmonte a botadero (bajo la ley de corte)", ag["ton_desmonte_botadero"], "t/día"),
             ("TOTAL MANIPULADO (lo que mueven los equipos)", ag["ton_manipuladas"], "t/día"),
             ("Mineral diluido enviado a planta", ag["ton_planta"], "t/día"),
             ("Ley de diseño", ag["ley_diseno"], "g/t"), ("Ley diluida", ag["ley_diluida"], "g/t"),
             ("Dilución global", ag["dilucion_global_pct"], "%"),
             ("Recuperación minera", ag["recuperacion_minera_pct"], "%"),
             ("Recuperación metalúrgica", ag["recuperacion_metalurgica_pct"], "%"),
             ("Metal de diseño", ag["metal_diseno_g"], "g Au/día"), ("Metal perdido en mina", ag["metal_perdido_g"], "g Au/día"),
             ("Metal a planta", ag["metal_planta_g"], "g Au/día"), ("Fino recuperado", ag["fino_g"], "g Au/día"),
             ("Metal en relaves", ag["relave_g"], "g Au/día"), ("Fino recuperado", ag["fino_oz"], "oz/día"),
             ("Cierre de balances de masa y metal", "SÍ" if ag["balance_ok"] else "NO", "")]
        self.t_bal.set_filas([[c, round(v, 2) if isinstance(v, float) else v, u] for c, v, u in b], fijos=[4])
        self.t_costos.set_filas([[n]+["n/d" if v is None else f"{v:,.2f}" for v in vals] for n,*vals in sustentacion.costos(r,self.datos["parametros"]["dias_mes"])])
        amp = r.get("ampliaciones")
        if amp:
            filas = [[f["nombre"], round(f["delta_mineral"], 1), round(f["delta_ingreso"]), round(f["costo_adicional"]),
                      round(f["margen_incremental"]), "—" if f["costo_por_t_adicional"] is None else round(f["costo_por_t_adicional"], 1),
                      "óptimo" if f["optima"] else "NO ÓPTIMO"] for f in amp["filas"] if f["valida"]]
            pos = [i for i, f in enumerate([x for x in amp["filas"] if x["valida"]]) if f["margen_incremental"] > 1e-6]
            self.t_amp.set_filas(filas, fijos=pos)
        self.fig3.clear()
        ax = self.fig3.subplots()
        etiquetas = ["Ingresos"] + [NOMBRE_LINEA_COSTO[k] for k in LINEAS_COSTO] + ["Costo de equipos", "Costo fijo de mina", "MARGEN NETO"]
        valores = [ag["ingreso"]] + [-ag["costos_variables"][k] for k in LINEAS_COSTO] + \
                  [-ag["costo_fijo_equipos"], -ag["costo_fijo_mina"], ag["margen_neto"]]
        colores = [COLOR_OK] + ["#C0392B"] * (len(LINEAS_COSTO) + 2) + [ACCENT]
        ax.barh(etiquetas[::-1], valores[::-1], color=colores[::-1])
        ax.axvline(0, color="black", lw=0.8)
        ax.set_xlabel("S/ por día operativo")
        ax.set_title("Ingresos, costos y margen del plan", fontsize=10, fontweight="bold")
        for i, v in enumerate(valores[::-1]):
            ax.text(v, i, f" {v:,.0f}", va="center", ha="left" if v >= 0 else "right", fontsize=7)
        self.cv3.draw_idle()

    # ------------------------------------------------------------------ limitantes y desarrollo
    def _tab_limitantes(self):
        f = self._pagina_desplazable("6. Limitantes y desarrollo", 780)
        self.lbl_lim = ttk.Label(f, text="", wraplength=940, font=("Segoe UI", 9, "bold"), foreground=AZUL)
        self.lbl_lim.pack(anchor="w", pady=(0, 4))
        ttk.Label(f, text="Se evalúan CONJUNTAMENTE equipos, ocupación de frentes, límites de disparos y reservas: cada restricción se relaja "
                          "10 % y se mide cuánto mejora el objetivo. No se elige el limitante por mayor utilización.",
                  foreground=MUTED, wraplength=940).pack(anchor="w")
        cuerpo = ttk.PanedWindow(f, orient="horizontal")
        cuerpo.pack(fill="both", expand=True, pady=6)
        izq, der = ttk.Frame(cuerpo), ttk.Frame(cuerpo)
        cuerpo.add(izq, weight=3)
        cuerpo.add(der, weight=2)
        self.t_lim = TablaEditable(izq, [
            dict(id="n", titulo="Restricción", ancho=210), dict(id="t", titulo="Tipo", ancho=190),
            dict(id="a", titulo="Activa", ancho=55), dict(id="u", titulo="Uso %", ancho=60, numerico=True),
            dict(id="g", titulo="+Objetivo al relajar 10 %", ancho=150, numerico=True),
            dict(id="gr", titulo="%", ancho=55, numerico=True)], height=15)
        self.t_lim.pack(fill="x", pady=(0, 6))
        ttk.Label(izq, text="Metas de desarrollo (avance mínimo mensual)", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.t_obl = TablaEditable(izq, [
            dict(id="n", titulo="Meta", ancho=150), dict(id="m", titulo="Mínimo m/mes", ancho=95, numerico=True),
            dict(id="d", titulo="Disparos mínimos", ancho=105, numerico=True), dict(id="p", titulo="Disparos del plan", ancho=105, numerico=True),
            dict(id="a", titulo="Activa", ancho=55), dict(id="c", titulo="Costo de oportunidad", ancho=130, numerico=True)], height=4)
        self.t_obl.pack(fill="x")
        self.fig4 = Figure(figsize=(4.6, 5.0), dpi=100, constrained_layout=True)
        self.cv4 = FigureCanvasTkAgg(self.fig4, master=der)
        self.cv4.get_tk_widget().pack(fill="both", expand=True)

    def _mostrar_limitantes(self):
        r = self.res
        lim = r.get("limitantes")
        if not lim:
            return
        un = lim["unidad"]
        pr = lim["principal"]
        self.lbl_lim.config(text=(f"LIMITANTE PRINCIPAL: {pr['nombre']} [{pr['tipo']}] — relajarla 10 % aumentaría el objetivo en "
                                  f"{pr['ganancia']:,.1f} {un} ({format(pr['ganancia_rel_pct'], '.2f') + ' %' if pr['ganancia_rel_pct'] is not None else 'n/d'})." if pr else
                                  "Ninguna restricción limita el objetivo."))
        self.t_lim.set_filas([[x["nombre"], x["tipo"], "SÍ" if x["activa"] else "no", round(x["uso_pct"], 1),
                               round(x["ganancia"], 2), round(x["ganancia_rel_pct"], 2) if x["ganancia_rel_pct"] is not None else "n/d"] for x in lim["filas"]],
                             alertas=[i for i, x in enumerate(lim["filas"]) if x["ganancia"] > 1e-9])
        self.t_obl.set_filas([[o["nombre"], o["metros_min"], o["disparos_min"], o["disparos_plan"],
                               "SÍ" if o["activa"] else "no", round(o["costo_oportunidad"], 2)] for o in lim["obligaciones"]])
        self.fig4.clear()
        ax = self.fig4.subplots()
        top = [x for x in lim["filas"] if x["ganancia"] > 1e-9][:8]
        if top:
            ax.barh([x["nombre"] for x in top][::-1], [x["ganancia"] for x in top][::-1], color=ACCENT)
            for i, x in enumerate(top[::-1]):
                ax.text(x["ganancia"], i, f" {x['ganancia']:,.1f}", va="center", fontsize=8)
        else:
            ax.text(0.5, 0.5, "Ninguna restricción limita", ha="center", va="center", transform=ax.transAxes)
        ax.set_xlabel(f"Aumento del objetivo ({un}) al relajar 10 %")
        ax.set_title("Restricciones limitantes (análisis conjunto)", fontsize=10, fontweight="bold")
        self.cv4.draw_idle()

    def verificar_factibilidad(self):
        try:
            datos = self.leer_datos_gui()
            diag = modelo.diagnosticar_factibilidad(datos, OBJ_TXT[self.cb_obj.get()])
        except modelo.ErrorDeValidacion as e:
            messagebox.showerror("Datos inválidos", str(e)); return
        if diag["factible"]:
            messagebox.showinfo("Metas de desarrollo", "Las metas de avance mínimo son FACTIBLES con los recursos, reservas y "
                                                       "límites actuales (verificación de la relajación continua).")
        else:
            messagebox.showwarning("Metas de desarrollo NO factibles", "\n\n".join("• " + x for x in diag["problemas"]))

    # ------------------------------------------------------------------ trazabilidad
    def _tab_traza(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="7. Trazabilidad")
        ttk.Label(f, text="Cada magnitud con su fórmula y los números del caso resuelto (se actualiza al resolver).",
                  foreground=MUTED).pack(anchor="w")
        self.txt_traza = ScrolledText(f, wrap="none", font=("Consolas", 10), bg=PAPER, fg=INK, padx=12, pady=10, relief="flat")
        self.txt_traza.pack(fill="both", expand=True, pady=4)
        self.txt_traza.config(state="disabled")

    # ------------------------------------------------------------------ vigencia de los resultados
    def _datos_cambiaron(self):
        self._invalidar("cambiaron los datos de entrada")

    def _invalidar(self, motivo, solo_escenarios=False):
        """Invalida resultados (y escenarios) cuando cambia algo de lo que dependen."""
        self.esc_res = None
        self._limpiar_escenarios()
        if solo_escenarios:              # los resultados del modelo base siguen vigentes
            self._actualizar_boton_exportar()
            return
        self.res = None
        self._limpiar_resultados()
        self.btn_export.state(["disabled"])
        self._banner(f"RESULTADOS INVALIDADOS: {motivo}. Pulse «RESOLVER MODELO» para recalcular. "
                     f"La exportación está bloqueada hasta entonces.", False)

    # ------------------------------------------------------------------ escenarios
    def _tab_escenarios(self):
        f = self._pagina_desplazable("8. Escenarios", 820)
        ttk.Label(f, text="Cada escenario modifica los datos actuales: unidades ENTERAS adicionales por etapa, cambio de "
                          "disponibilidad (puntos %), multiplicador de rendimientos y multiplicador de tiempos IMPRODUCTIVOS "
                          "reducibles (maniobras, traslados, esperas). Los tiempos de seguridad y técnicos no pueden "
                          "reducirse: su multiplicador solo admite valores ≥ 1.", foreground=MUTED, wraplength=940).pack(anchor="w")
        cols = [dict(id="n", titulo="Escenario", ancho=180, editable=True)]
        for et in ETAPAS:
            cols.append(dict(id="N_" + et, titulo="+" + NOMBRE_ETAPA[et][:5] + ".", ancho=58, editable=True, numerico=True))
        cols += [dict(id="ddf", titulo="ΔDF (pts %)", ancho=80, editable=True, numerico=True),
                 dict(id="rm", titulo="× Rend.", ancho=65, editable=True, numerico=True),
                 dict(id="ti", titulo="× Improd.", ancho=75, editable=True, numerico=True),
                 dict(id="to", titulo="× Oblig. (≥1)", ancho=90, editable=True, numerico=True)]
        self.t_esc = TablaEditable(f, cols, height=9, on_change=lambda: self._invalidar("cambió la tabla de escenarios", True))
        self.t_esc.pack(fill="x", pady=6)
        bt = ttk.Frame(f)
        bt.pack(anchor="w")
        ttk.Button(bt, text="Agregar escenario", command=lambda: self.t_esc.agregar(["Nuevo escenario"] + [0] * 6 + [0, 1, 1, 1])).pack(side="left", padx=3)
        ttk.Button(bt, text="Eliminar seleccionado", command=self.t_esc.eliminar_seleccion).pack(side="left", padx=3)
        ttk.Button(bt, text="Restaurar escenarios", command=self._restaurar_escenarios).pack(side="left", padx=3)
        ttk.Button(bt, text="▶ Ejecutar escenarios", style="Accion.TButton", command=self.correr_escenarios).pack(side="left", padx=12)

        cuerpo = ttk.PanedWindow(f, orient="horizontal")
        cuerpo.pack(fill="both", expand=True, pady=6)
        izq, der = ttk.Frame(cuerpo), ttk.Frame(cuerpo)
        cuerpo.add(izq, weight=3)
        cuerpo.add(der, weight=2)
        self.t_esc_res = TablaEditable(izq, [
            dict(id="n", titulo="Escenario", ancho=170),
            dict(id="t", titulo="t/día (entero)", ancho=90, numerico=True),
            dict(id="tl", titulo="t/día (continuo)", ancho=100, numerico=True),
            dict(id="m", titulo="Contribución S/d", ancho=150, numerico=True),
            dict(id="net", titulo="Margen neto S/d", ancho=145, numerico=True),
            dict(id="c", titulo="Etapa saturada", ancho=105),
            dict(id="d", titulo="Δ vs base (%)", ancho=135, numerico=True),
            dict(id="e", titulo="Solver", ancho=80)], height=12)
        ttk.Label(izq, text="Δ vs base: mineral o margen neto, según objetivo. El margen neto incluye costos fijos.", foreground=MUTED, wraplength=460).pack(anchor="w", pady=(0, 5))
        self.t_esc_res.pack(fill="both", expand=True)
        self.fig2 = Figure(figsize=(4.6, 4.2), dpi=100, constrained_layout=True)
        self.cv2 = FigureCanvasTkAgg(self.fig2, master=der)
        self.cv2.get_tk_widget().pack(fill="both", expand=True)

    def _limpiar_escenarios(self):
        self.t_esc_res.set_filas([])
        self.fig2.clear()
        self.cv2.draw_idle()

    def _restaurar_escenarios(self):
        self._cargar_escenarios()
        self._invalidar("se restauraron los escenarios", True)

    def _cargar_escenarios(self):
        filas = []
        for e in modelo.ESCENARIOS_BASE:
            filas.append([e["nombre"]] + [e["dN"].get(et, 0) for et in ETAPAS] +
                         [round(e["dDF"] * 100, 4), e["rend_mult"], e["t_improd_mult"], e["t_obligatorio_mult"]])
        self.t_esc.set_filas(filas)

    def _leer_escenarios(self):
        out, errores = [], []
        for fila in self.t_esc.get_filas():
            try:
                dN = {et: num(fila[1 + k], "equipos adicionales") for k, et in enumerate(ETAPAS)}
                out.append(dict(nombre=str(fila[0]).strip(), dN={k: v for k, v in dN.items() if v != 0},
                                dDF=num(fila[7], "ΔDF") / 100, rend_mult=num(fila[8], "× Rend."),
                                t_improd_mult=num(fila[9], "× Improd."), t_obligatorio_mult=num(fila[10], "× Oblig.")))
            except ValueError as e:
                errores.append(f"Escenario '{fila[0]}': {e}")
        if errores:
            raise modelo.ErrorDeValidacion(errores)
        if not out:
            raise modelo.ErrorDeValidacion(["Agregue al menos un escenario (el primero se toma como base)."])
        return out

    def correr_escenarios(self):
        try:
            datos = self.leer_datos_gui()
            escs = self._leer_escenarios()
        except modelo.ErrorDeValidacion as e:
            messagebox.showerror("Datos inválidos", str(e)); return
        self.config(cursor="watch"); self.update_idletasks()
        try:
            self.esc_res = modelo.ejecutar_escenarios(datos, escs, OBJ_TXT[self.cb_obj.get()])
        except (modelo.ErrorDeValidacion, modelo.ErrorSolucion) as e:
            self.esc_res = None
            messagebox.showerror("No se pudieron ejecutar los escenarios", str(e)); return
        finally:
            self.config(cursor="")
        self.t_esc_res.set_filas([[e["nombre"], round(e["ton_int"], 1), round(e["ton_lp"], 1), round(e["contribucion_int"]), round(e["margen_neto"]),
                                   e["cuello"], (f"{e['delta_pct']:+.1f}%" if e["delta_pct"] is not None else "n/d"), "óptimo" if e["optima"] else "NO ÓPTIMO"]
                                  for e in self.esc_res])
        self.fig2.clear()
        ax = self.fig2.subplots()
        nombres = [e["nombre"] for e in self.esc_res][::-1]
        economico = OBJ_TXT[self.cb_obj.get()] == "margen"
        metrica = "margen_neto" if economico else "ton_int"
        vals = [e[metrica] for e in self.esc_res][::-1]
        base = self.esc_res[0][metrica]
        ax.barh(nombres, vals, color=[COLOR_OK if v > base + 1e-6 else COLOR_ALTO if v < base - 1e-6 else "#7F8FA9" for v in vals])
        ax.axvline(base, color="black", ls="--", lw=1)
        ax.set_xlabel("Margen neto (S/día)" if economico else "Mineral aprovechable (t/día)")
        ax.set_title("Margen neto por escenario (línea = base)" if economico else "Mineral por escenario (línea = base)", fontsize=10, fontweight="bold")
        for i, v in enumerate(vals):
            ax.text(v, i, f" {v:,.0f} ", va="center", ha="left" if v >= 0 else "right", fontsize=8)
        ax.set_xlim(min(0, min(vals)*1.18), max(1, max(vals)*1.18))
        self.cv2.draw_idle()
        self._actualizar_boton_exportar()

    # ------------------------------------------------------------------ modelo matemático
    def _tab_personalizado(self):
        f=self._pagina_desplazable("10. Simulador personalizado", 1250)
        self.sim_base=None; self.sim_cambios={}; self.sim_resultado=None
        ttk.Label(f,text="1. Captura los datos actuales.  2. Agrega uno o varios cambios.  3. Compara ambos planes. La base activa no se modifica.",wraplength=780).pack(anchor="w")
        bar=ttk.Frame(f); bar.pack(fill="x",pady=5)
        ttk.Button(bar,text="Capturar base actual",command=self._sim_capturar).pack(side="left")
        self.sim_estado=ttk.Label(bar,text="Sin base capturada"); self.sim_estado.pack(side="left",padx=10)
        self.sim_param=ttk.Combobox(f,state="readonly"); self.sim_param.pack(fill="x",pady=4)
        self.sim_param.bind("<<ComboboxSelected>>",self._sim_seleccion)
        bar=ttk.Frame(f); bar.pack(fill="x")
        self.sim_original=ttk.Label(bar,text="Original: —"); self.sim_original.pack(side="left",padx=4)
        self.sim_valor=ttk.Entry(bar,width=15); self.sim_valor.pack(side="left",padx=4)
        ttk.Button(bar,text="Agregar / actualizar cambio",command=self._sim_agregar).pack(side="left",padx=4)
        ttk.Button(bar,text="Limpiar cambios",command=self._sim_limpiar).pack(side="left")
        self.sim_lista=TablaEditable(f,[dict(id="p",titulo="Parámetro",ancho=480),dict(id="a",titulo="Original",ancho=100),dict(id="b",titulo="Nuevo",ancho=100)],height=4); self.sim_lista.pack(fill="x",pady=5)
        bar=ttk.Frame(f); bar.pack(fill="x")
        ttk.Button(bar,text="Comparar planes",style="Accion.TButton",command=self._sim_comparar).pack(side="left")
        ttk.Button(bar,text="Exportar comparación CSV",command=self._sim_exportar).pack(side="left",padx=5)
        self.sim_tabla=TablaEditable(f,[dict(id=k,titulo=t,ancho=w) for k,t,w in [("m","Indicador",220),("a","Base",115),("b","Modificado",115),("d","Diferencia",115),("p","Cambio %",90)]],height=17); self.sim_tabla.pack(fill="x",pady=5)
        self.sim_texto=ScrolledText(f,height=8,wrap="word",font=("Segoe UI",10),bg=PAPER,fg=INK); self.sim_texto.pack(fill="both",expand=True)
        self.sim_texto.configure(state="disabled")

    def _sim_text(self,text):
        self.sim_texto.configure(state="normal"); self.sim_texto.delete("1.0","end"); self.sim_texto.insert("1.0",text); self.sim_texto.configure(state="disabled")

    def _sim_capturar(self):
        try: d=self.leer_datos_gui()
        except modelo.ErrorDeValidacion as e: messagebox.showerror("Datos inválidos",str(e)); return
        self.sim_base=d; self.sim_obj=OBJ_TXT[self.cb_obj.get()]; self.sim_catalogo=sustentacion.catalogo(d)
        self.sim_param.configure(values=list(self.sim_catalogo)); self.sim_param.current(0); self._sim_seleccion()
        self._sim_limpiar(); self.sim_estado.configure(text="Base congelada · objetivo: "+self.sim_obj)

    def _sim_seleccion(self,event=None):
        if self.sim_base is None: return
        ruta=self.sim_catalogo[self.sim_param.get()]; v=sustentacion.valor(self.sim_base,ruta)
        self.sim_original.configure(text=f"Original: {v:g}"); self.sim_valor.delete(0,"end"); self.sim_valor.insert(0,str(v))

    def _sim_limpiar(self):
        self.sim_cambios={}; self.sim_lista.set_filas([]); self._sim_invalidar()

    def _sim_invalidar(self):
        self.sim_resultado=None; self.sim_tabla.set_filas([]); self._sim_text("Compare los planes para ver resultados. Los tiempos de seguridad y mínimos no se editan en este simulador.")

    def _sim_agregar(self):
        if self.sim_base is None: messagebox.showwarning("Simulador","Capture primero la base."); return
        try: v=num(self.sim_valor.get(),"Nuevo valor")
        except ValueError as e: messagebox.showerror("Valor inválido",str(e)); return
        self.sim_cambios[self.sim_catalogo[self.sim_param.get()]]=v
        self.sim_lista.set_filas([(n,sustentacion.valor(self.sim_base,r),self.sim_cambios[r]) for n,r in self.sim_catalogo.items() if r in self.sim_cambios]); self._sim_invalidar()

    def _sim_comparar(self):
        if self.sim_base is None: messagebox.showwarning("Simulador","Capture primero la base."); return
        self._sim_invalidar()
        try: self.sim_resultado=sustentacion.comparar(self.sim_base,self.sim_cambios,self.sim_obj)
        except (ValueError,modelo.ErrorDeValidacion,modelo.ErrorSolucion) as e: messagebox.showerror("No se pudo comparar",str(e)); return
        _,a,b,filas=self.sim_resultado
        self.sim_tabla.set_filas([[f[0]]+["n/d" if v is None else f"{v:,.2f}" for v in f[1:]] for f in filas])
        texto=[f"Objetivo: {self.sim_obj}. Base capturada; no se altera al editar otros módulos.",f"Solver: {a['solver']['estado']} → {b['solver']['estado']}",f"Disparos mensuales: {a['disparos_mes']} → {b['disparos_mes']}","Restricciones activas (plan entero): "+", ".join(a['activas_int'])+" → "+", ".join(b['activas_int']),"Disparos por frente: "+"; ".join(f"{x['id']}: {x['d_mes']} → {y['d_mes']}" for x,y in zip(a['plan'],b['plan'])),"Un cambio sin efecto en producción puede modificar costos o capacidad disponible. No implica un error.","Costo por tonelada = costo total / mineral recuperado; margen = ingresos − costos totales. Datos ficticios."]
        self._sim_text("\n".join(texto))

    def _sim_exportar(self):
        if self.sim_resultado is None: messagebox.showwarning("Simulador","Compare primero los planes."); return
        path=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if not path: return
        import csv
        try:
            with open(path,"w",encoding="utf-8-sig",newline="") as f:
                w=csv.writer(f,delimiter=";"); w.writerow(["Objetivo",self.sim_obj]); w.writerow(["Parámetro","Original","Nuevo"])
                for n,r in self.sim_catalogo.items():
                    if r in self.sim_cambios: w.writerow([n,sustentacion.valor(self.sim_base,r),self.sim_cambios[r]])
                w.writerow([]); w.writerow(["Indicador","Base","Modificado","Diferencia","Cambio %"]); w.writerows(self.sim_resultado[3])
        except OSError as e: messagebox.showerror("Exportación",str(e)); return
        messagebox.showinfo("Exportación","Comparación guardada.")

    def _tab_modelo(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="9. Modelo matemático")
        t = ScrolledText(f, wrap="word", font=("Consolas", 10), bg=PAPER, fg=INK, padx=12, pady=10, relief="flat")
        t.pack(fill="both", expand=True)
        t.insert("end", modelo.TEXTO_MODELO)
        t.config(state="disabled")

    # ------------------------------------------------------------------ datos <-> GUI
    def poner_datos_gui(self, d):
        p = d["parametros"]
        est = d.get("estado_parametros") or {}
        self.t_param.set_filas([[cat, desc, p[c], u, (est.get(c) or {}).get("estado", ESTADO_FICTICIO),
                                 (est.get(c) or {}).get("fuente", "")] for c, cat, desc, u, _v in PARAM_META],
                               fijos=[i for i, m in enumerate(PARAM_META) if m[1] in (CAT_SEGURIDAD, CAT_TECNICO, CAT_MINIMO)])
        self.t_fr.set_filas([[f["id"], f["nombre"], f["tipo_labor"], f["ancho_m"], f["alto_m"], f["long_taladro_m"],
                              f["n_taladros"], f["eficiencia_avance"], f["densidad_t_m3"], f["ley_au_gt"],
                              f["distancia_m"], f["dist_scoop_m"], f["ratio_relleno"], f["disparos_max"],
                              f["dilucion_pct"], f["recuperacion_minera_pct"], f["avance_min_m_mes"],
                              f["reserva_mineral_t"], f["limite_explotacion_pct"]]
                             for f in d["frentes"]])
        e = d["equipos"]
        self.t_eq.set_filas([[NOMBRE_ETAPA[k], e[k]["equipo"], e[k]["n"], e[k]["df"], e[k]["ut"],
                              e[k]["rend"], e[k]["unidad"], e[k]["costo_mes_usd"]] for k in ETAPAS])

    def leer_datos_gui(self):
        """Lee las tablas y VALIDA con modelo.validar_datos(). Lanza modelo.ErrorDeValidacion con todos los errores."""
        errores = []

        def n(v, nombre):
            try:
                return num(v, nombre)
            except ValueError as e:
                errores.append(str(e))
                return float("nan")

        p = {c: n(fila[2], desc) for (c, _cat, desc, _u, _v), fila in zip(PARAM_META, self.t_param.get_filas())}
        claves = ["ancho_m", "alto_m", "long_taladro_m", "n_taladros", "eficiencia_avance", "densidad_t_m3",
                  "ley_au_gt", "distancia_m", "dist_scoop_m", "ratio_relleno", "disparos_max", "dilucion_pct",
                  "recuperacion_minera_pct", "avance_min_m_mes", "reserva_mineral_t", "limite_explotacion_pct"]
        frentes = []
        for fila in self.t_fr.get_filas():
            f = dict(id=str(fila[0]).strip(), nombre=str(fila[1]), tipo_labor=str(fila[2]))
            for k, v in zip(claves, fila[3:]):
                f[k] = n(v, f"Frente {fila[0]} · {k}")
            frentes.append(f)
        equipos = {}
        for et, fila in zip(ETAPAS, self.t_eq.get_filas()):
            equipos[et] = dict(equipo=fila[1], n=n(fila[2], f"N° {NOMBRE_ETAPA[et]}"), df=n(fila[3], f"DF {NOMBRE_ETAPA[et]}"),
                               ut=n(fila[4], f"UT {NOMBRE_ETAPA[et]}"), rend=n(fila[5], f"Rendimiento {NOMBRE_ETAPA[et]}"),
                               unidad=fila[6], costo_mes_usd=n(fila[7], f"Costo mensual {NOMBRE_ETAPA[et]}"))
        if errores:
            raise modelo.ErrorDeValidacion(errores)
        estado = {c: dict(estado=str(fila[4]).strip(), fuente=str(fila[5]).strip())
                  for (c, *_r), fila in zip(PARAM_META, self.t_param.get_filas())}
        datos = {"parametros": p, "frentes": frentes, "equipos": equipos, "estado_parametros": estado}
        modelo.exigir_datos_validos(datos)
        return datos

    # ------------------------------------------------------------------ acciones
    def cargar_ejemplo(self, resolver=False):
        self.poner_datos_gui(datos_ejemplo())
        self._cargar_escenarios()
        self._invalidar("se cargaron los datos de ejemplo")
        if resolver:
            self.resolver(cambiar_pestana=False)

    def resolver(self, cambiar_pestana=True):
        try:
            datos = self.leer_datos_gui()
        except modelo.ErrorDeValidacion as e:
            messagebox.showerror("Datos inválidos", str(e)); return
        self.config(cursor="watch"); self.update_idletasks()
        try:
            res = modelo.analizar(datos, OBJ_TXT[self.cb_obj.get()])
        except (modelo.ErrorDeValidacion, modelo.ErrorSolucion) as e:
            self.res = None
            self._limpiar_resultados()
            self._banner("NO HAY RESULTADOS: el solucionador no entregó una solución verificable.", False)
            messagebox.showerror("Error al resolver el modelo", str(e)); return
        finally:
            self.config(cursor="")
        self.res, self.datos = res, datos
        self.esc_res = None
        self._limpiar_escenarios()
        self.mostrar_resultados()
        self._actualizar_boton_exportar()
        if cambiar_pestana:
            self.nb.select(3)

    def _vigente(self):
        """True si los resultados actuales corresponden a los datos y objetivo actuales."""
        if self.res is None:
            return False
        try:
            datos = self.leer_datos_gui()
        except modelo.ErrorDeValidacion:
            return False
        return self.res["huella"] == modelo.huella_datos(datos, OBJ_TXT[self.cb_obj.get()])

    def _actualizar_boton_exportar(self):
        self.btn_export.state(["!disabled"] if self._vigente() else ["disabled"])

    def importar(self):
        path = filedialog.askopenfilename(title="Importar base de datos", filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        try:
            d, avisos, version = excel_io.importar_excel(path)
        except (excel_io.ErrorImportacion, modelo.ErrorDeValidacion) as e:
            messagebox.showerror("No se pudo importar", str(e)); return
        self.poner_datos_gui(d)
        self._invalidar("se importó una base de datos")
        self.resolver(cambiar_pestana=False)
        if avisos:
            messagebox.showwarning(f"Base de datos V{version} migrada a V1.3",
                                   "\n\n".join("• " + a for a in avisos))
        else:
            messagebox.showinfo("Importado", "Base de datos cargada y modelo resuelto.")

    def guardar_bd(self):
        try:
            d = self.leer_datos_gui()
        except modelo.ErrorDeValidacion as e:
            messagebox.showerror("Datos inválidos", str(e)); return
        path = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="Base_de_datos_mina.xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if path:
            excel_io.guardar_datos(path, d)
            messagebox.showinfo("Guardado", "Base de datos guardada en:\n" + path)

    def exportar(self):
        """Exporta SOLO resultados vigentes; nunca recalcula en silencio."""
        if not self._vigente():
            messagebox.showwarning("Resultados desactualizados",
                                   "No hay resultados vigentes para los datos y la función objetivo actuales.\n"
                                   "Pulse «RESOLVER MODELO» y vuelva a exportar.")
            self._actualizar_boton_exportar()
            return
        path = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="Resultados_optimizacion.xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        try:
            datos = self.leer_datos_gui()
            excel_io.exportar_resultados(path, datos, self.res, self.esc_res)
        except modelo.ResultadoObsoleto as e:
            messagebox.showwarning("Resultados desactualizados", str(e)); return
        except PermissionError:
            messagebox.showerror("Error", "No se pudo escribir el archivo. ¿Está abierto en Excel?"); return
        messagebox.showinfo("Exportado", "Resultados guardados en:\n" + path +
                            ("" if self.esc_res else "\n\n(No se incluyeron escenarios: ejecútelos para agregarlos.)"))


def autotest(ruta, con_gui=True):
    """Verificación automática del programa (también del .exe): motor, Excel y, si se pide, la interfaz.

    Escribe el informe en 'ruta' y devuelve 0 si todo está bien, 1 si falla el motor/Excel, 2 si falla la interfaz.
    """
    import os
    import tempfile
    import traceback
    lineas = [f"AUTOTEST Optimizador Minero {VERSION}"]
    codigo = 0
    try:
        d = datos_ejemplo()
        r = modelo.analizar(d)
        assert r["solver"]["optima"] and r["agregados"]["balance_ok"] and r["ton_int"] > 0, "resultado del modelo inválido"
        lineas.append(f"motor: ok  mineral={r['ton_int']:.4f} t/día  manipulado={r['ton_manip_int']:.4f} t/día  estado={r['solver']['estado']}")
        with tempfile.TemporaryDirectory() as tmp:
            bd, rs = os.path.join(tmp, "bd.xlsx"), os.path.join(tmp, "res.xlsx")
            excel_io.guardar_datos(bd, d)
            d2, avisos, version = excel_io.importar_excel(bd)
            assert d2 == d and version == "1.3" and not avisos, "la base de datos no se reimporta igual"
            excel_io.exportar_resultados(rs, d, r)
            assert os.path.getsize(rs) > 0
        lineas.append("excel: ok (guardar, importar y exportar)")
    except Exception:                                    # noqa: BLE001
        lineas.append("FALLA en motor/Excel:\n" + traceback.format_exc())
        codigo = 1
    if codigo == 0 and con_gui:
        try:
            app = App()
            app.update()
            assert app.res is not None and app.kpis["estado"].cget("text") == "ÓPTIMO PROBADO", "la interfaz no resolvió el modelo"
            app.destroy()
            lineas.append("interfaz: ok")
        except Exception:                                # noqa: BLE001
            lineas.append("FALLA en la interfaz:\n" + traceback.format_exc())
            codigo = 2
    lineas.append("RESULTADO: " + ("OK" if codigo == 0 else f"FALLA (código {codigo})"))
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lineas) + "\n")
    return codigo


if __name__ == "__main__":
    import sys
    if "--autotest" in sys.argv or "--autotest-sin-gui" in sys.argv:
        i = sys.argv.index("--autotest" if "--autotest" in sys.argv else "--autotest-sin-gui")
        destino = sys.argv[i + 1] if len(sys.argv) > i + 1 else "autotest.txt"
        sys.exit(autotest(destino, con_gui="--autotest" in sys.argv))
    App().mainloop()
