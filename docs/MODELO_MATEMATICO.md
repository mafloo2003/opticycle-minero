# Modelo matemático V1.3

```text
MODELO MATEMÁTICO  -  V1.3  (planificación agregada mensual)
============================================================

ALCANCE
  Modelo de planificación AGREGADA MENSUAL: dimensiona horas-equipo y ocupación de frentes para un mes de N días
  operativos. No programa guardias diarias, no asigna equipos individuales a labores ni simula eventos.
  Todos los parámetros de ejemplo son FICTICIOS salvo los marcados «Validado» con su fuente.

CONJUNTOS
  f = 1..F       frentes; cada uno es «Corte y relleno» (CyR) o «Desarrollo» (DES)
  i ∈ {perforación, voladura, carguío, limpieza, transporte, relleno}

VARIABLE DE DECISIÓN
  d_f ∈ ℤ≥0   número de disparos (rounds) por MES en el frente f

1. MATERIAL Y METAL POR DISPARO (V1.3)
  O0_f = V_f · ρ                 toneladas in situ de diseño (V_f = ancho · alto · L · η)
  D_f  = dilución / 100          D = W / (O + W)   (desmonte W sobre el material total mineral + desmonte)
  Rm_f = recuperación minera / 100        (≠ recuperación metalúrgica de la planta)
  g_f  = ley de diseño (g/t);  g_d = ley del desmonte de dilución (g/t);  gc = ley de corte (g/t)

  Ley diluida del frente:   g'_f = (1 − D_f) · g_f + D_f · g_d
  Clasificación:            MINERAL si g'_f ≥ gc;   DESMONTE (todo el material a botadero) si g'_f < gc

  Frente MINERAL:   O_f = Rm_f · O0_f                  mineral recuperado (t)
                    W_f = O_f · D_f / (1 − D_f)        desmonte de dilución (t)
                    M_f = O_f + W_f                    material MANIPULADO (t)
                    metal a planta = O_f · g_f + W_f · g_d
                    metal perdido en mina = (1 − Rm_f) · O0_f · g_f
  Frente DESMONTE:  O_f = 0,  M_f = O0_f,  todo a botadero (metal en botadero = M_f · g_f)

  Fino recuperado (oz) = metal a planta · (recuperación metalúrgica / 100) / 31,1035

  BALANCES (se verifican en cada resolución):
    masa :  O0 = O + (pérdida de mineral) ;   M = O + W (mineral + desmonte)
    metal:  diseño = a planta + perdido en mina + en botadero ;   a planta = fino + relaves

2. HORAS-EQUIPO POR DISPARO (usan el material MANIPULADO M_f)
  T_carg = (1 − r) · M_f ;  T_limp = r · M_f ;  el transporte mueve M_f una sola vez     (r = material remanente)
  perforación : N_taladros · L / rend_perf          voladura : N_taladros / rend_vol
  carguío     : [T_carg / (cuchara · llenado)] · ciclo_scoop / 60
  limpieza    : scoop -> [T_limp / (cuchara · llenado_limp)] · ciclo_scoop / 60 (comparte horas del scoop)
                cuadrilla -> r · V_f / rend_limp
  transporte  : [M_f / (cap_camión · llenado)] · ciclo_viaje / 60
  relleno     : V_f · ratio_relleno / rend_rell
  ciclo_scoop = t_fijo + d_scoop / v_cargado + d_scoop / v_vacío   (min)

3. OCUPACIÓN DEL FRENTE
  Secuenciales (ocupan el frente): perforación, voladura, ventilación y reingreso, desatado, carguío, limpieza,
  improductivos reducibles y, SOLO en CyR, relleno y habilitación. Paralelas: transporte y relleno diferido de DES.
  Espera calendario (sin equipo): curado del relleno (solo CyR).
  T_ocup,f = T_trab,f + T_esp,f · H / 24

4. RECURSOS
  H = guardias/día · horas efectivas/guardia (≤ 24);  N = días operativos por mes
  Cap_i = N_i · H · DF_i · UT_i     (N_i entero;  limpieza con scoop comparte Cap_carguío)

5. FUNCIÓN OBJETIVO
  Productivo:  Max Z = (1/N) · Σ_f O_f · d_f        toneladas de MINERAL aprovechable por día
               (el desmonte NO cuenta como producción, pero SÍ consume horas de equipo)
  Económico:   Max Z = (1/N) · Σ_f contribución_f · d_f   (S/día)   — CONTRIBUCIÓN = ingresos − costos variables
               Los costos fijos CF (equipos + mina, S/día) no dependen de d_f: max contribución ≡ max margen neto
               = contribución − CF dentro de cada corrida. Por eso el solver, su cota y su brecha están en contribución
               (y se informan también en margen neto restando CF). Entre corridas con distinto equipo CF cambia: los
               escenarios y las ampliaciones se COMPARAN siempre por MARGEN NETO.
               Variación % = (valor − base) / |base| · 100 (correcta con base negativa; no definida si la base es 0).

6. RESTRICCIONES
  (1) Capacidad de etapa i:        Σ_f h_if · d_f ≤ N · Cap_i
  (2) Ocupación de frente f:       T_ocup,f · d_f ≤ N · H
  (3) Límites del frente f:        lb_f ≤ d_f ≤ ub_f
        lb_f = ⌈avance_min_m_mes / avance_por_disparo_f⌉                     (meta de desarrollo)
        ub_f = mín( dmax_f · N ,  ⌊reserva_f · límite_explotación_f / O0_f⌋ )   (disparos y reservas)
  (4) Integridad:                  d_f ∈ ℤ

7. MODELO ECONÓMICO (sin doble contabilización)
  Costos VARIABLES (por unidad real que los causa):
    perforación S/m · metros ;  voladura S/taladro · taladros ;  carguío y transporte S/t · M_f ;
    relleno S/m³ · m³ ;  planta S/t · mineral enviado a planta ;  desmonte S/t · t a botadero ;
    general S/t · M_f  (SOLO lo no desglosado arriba: si se itemiza una línea, no se repite aquí)
  Costos FIJOS: equipos = Σ N_i · costo_mensual_i (por unidad y mes);  mina = costo fijo mensual. Se reparten entre N días.
  Ingreso = fino (oz) · precio (S/oz) ;  contribución = ingreso − costos variables
  Margen neto = contribución − costo de equipos − costo fijo de mina
  Ampliación de flota: costo adicional = Δ costo variable + Δ costo mensual de los equipos agregados;
    margen incremental = Δ ingreso − costo adicional  (se re-optimiza el plan con el equipo adicional).

8. TIEMPOS DE SEGURIDAD Y MÍNIMOS TÉCNICOS
  Ventilación, desatado, curado y habilitación NO se reducen en escenarios (multiplicador ≥ 1). Además, cada uno
  tiene un MÍNIMO TÉCNICO configurable (min_t_*): un tiempo por debajo de su mínimo se rechaza. Un mínimo en 0 es
  admisible (modo de equivalencia con V1.2) pero genera el aviso «PROTECCIÓN DESACTIVADA». Los valores por defecto
  son FICTICIOS; el estado de cada parámetro (Ficticio / Validado + fuente) se guarda con la base de datos.

9. RESTRICCIONES LIMITANTES (análisis conjunto)
  Se relaja 10 % cada restricción por separado (capacidad de cada etapa, ocupación de cada frente, límite de
  disparos y reserva de cada frente), se resuelve de nuevo la relajación continua y se ordena por aumento del
  objetivo. No se elige por mayor utilización. Los avances mínimos se informan como obligaciones con su costo de
  oportunidad (diferencia del objetivo al quitar la obligación).

10. FACTIBILIDAD DE METAS DE DESARROLLO
  Si no existe plan con lb_f ≤ d_f ≤ ub_f, se resuelve un PL elástico que mide cuánto falta en cada restricción y se
  informa qué meta es inalcanzable (por reservas, límite de disparos, ocupación o capacidad de equipos).

SOLUCIÓN Y VERIFICACIÓN
  • Relajación continua (PL, HiGHS): cota superior y PRECIOS SOMBRA (solo válidos en la relajación continua).
  • Modelo entero (MILP, HiGHS): plan final; se informa estado, cota y brecha de optimalidad.
  • Se comprueban todas las restricciones (tolerancia relativa 1e-6). Una solución factible no probada óptima se
    muestra como tal; nunca se redondean soluciones continuas para fabricar una entera.
  • Cuello de botella clásico = etapa saturada de la relajación con mayor precio sombra; la LIMITANTE PRINCIPAL se
    obtiene del análisis conjunto (sección 9).
```
