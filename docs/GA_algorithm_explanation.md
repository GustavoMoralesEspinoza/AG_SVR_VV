# Genetic Algorithm Framework for Coordinated Voltage Control in Distribution Networks

## 1. General Overview

Este documento describe el marco de optimización basado en algoritmo genético (Genetic Algorithm, GA) usado para coordinar el control de tensión en redes de distribución con alta penetración fotovoltaica. El objetivo metodológico es encontrar una estrategia de control que combine ajustes de referencia de reguladores de tensión tipo SVR, implementados en OpenDSS como `RegControl`, con parámetros de una curva Volt-Var aplicada a inversores fotovoltaicos mediante `InvControl`.

El flujo computacional está dividido en dos responsabilidades principales:

- `Base_Data_SVR_VV_GA_ready_v4_export.py`: implementa la interfaz de evaluación de cromosomas. Este archivo compila la red OpenDSS, redirige el escenario fotovoltaico cuando existe `cenario_GD.dss`, detecta PVSystems, detecta y agrupa reguladores SVR, aplica los genes de control, ejecuta simulaciones horarias de 24 h y extrae indicadores técnicos.
- `AG_SVR_VoltVar_Binary_v4.py`: implementa el algoritmo genético binario, incluyendo codificación, inicialización poblacional, evaluación de fitness, selección, crossover, mutación, elitismo, registro histórico y gráficas de convergencia.

Cada solución candidata representa una combinación de:

- Pasos discretos aplicados a las referencias de tensión de grupos SVR.
- Parámetros continuos, derivados desde códigos binarios, para una curva Volt-Var de inversores fotovoltaicos.

La evaluación técnica de cada candidato se realiza mediante simulaciones diarias de 24 horas en OpenDSS. Los indicadores extraídos incluyen problemas de tensión, flujo reverso, pérdidas eléctricas, cargamento del transformador y potencia activa/reactiva de los PVSystems.

## 2. Problem Formulation

La alta penetración de generación fotovoltaica distribuida altera el perfil operativo de redes de distribución. En horarios de elevada irradiancia y baja demanda local, los flujos de potencia pueden invertirse desde alimentadores hacia la subestación, provocando sobretensiones, cambios en las pérdidas eléctricas y operación crítica de transformadores y reguladores.

Los principales fenómenos considerados por el código son:

- Sobretensión y subtensión en barras de media tensión.
- Flujo reverso en la subestación, identificado mediante potencia activa negativa.
- Pérdidas activas acumuladas a lo largo del día.
- Cargamento aparente del transformador.
- Interacción entre SVR, curvas Volt-Var e inyección fotovoltaica.

El problema de optimización puede formularse como:

$$
\min_x F(x)
$$

donde:

$$
x = [s_1, s_2, \ldots, s_N, V_2, V_4, Q]
$$

es el cromosoma que representa las variables de control. Los genes $s_g$ son variables discretas asociadas a grupos SVR, mientras que $V_2$, $V_4$ y $Q$ parametrizan la curva Volt-Var.

De forma general, la función objetivo puede expresarse como una combinación ponderada de indicadores técnicos:

$$
F(x)=w_1 N_{\mathrm{viol}}(x)+w_2 E_{\mathrm{loss}}(x)+w_3 RPF(x)+w_4 L_{\mathrm{trafo}}(x)
$$

> TODO: Define the exact fitness function weights according to the final experimental setup.

En la implementación actual de `AG_SVR_VoltVar_Binary_v4.py`, la función fitness no usa todos esos términos simultáneamente. El fitness implementado minimiza principalmente la suma de potencia reactiva fotovoltaica absoluta durante el intervalo horario 7:00-18:00, con penalización por barras con violación de tensión.

## 3. Chromosome Encoding

El archivo `Base_Data_SVR_VV_GA_ready_v4_export.py` define la estructura metodológica del cromosoma mediante `BaseDataSVR.get_chromosome_length()` y `BaseDataSVR.get_gene_names()`. Para una red con $N$ grupos SVR detectados automáticamente, la longitud del cromosoma real es:

$$
L = N + 3
$$

La estructura usada por `BaseDataSVR.evaluate_chromosome()` es:

```text
chromosome = [svr_step_group_1, svr_step_group_2, ..., svr_step_group_N, V2, V4, Q]
```

Los primeros $N$ genes corresponden a pasos de referencia de tensión para grupos SVR. Los tres últimos genes corresponden a:

- `vv_V2_pu`: punto de rodilla del lado de baja tensión.
- `vv_V4_pu`: punto de rodilla del lado de alta tensión.
- `vv_Q_ratio`: razón de potencia reactiva.

Los nombres son generados por `get_gene_names()` como:

```text
[svr_step_<group1>, ..., svr_step_<groupN>, vv_V2_pu, vv_V4_pu, vv_Q_ratio]
```

En `AG_SVR_VoltVar_Binary_v4.py`, el GA usa una codificación binaria de 3 bits por gen mediante la clase `BinaryCodec3`. Cada gen binario representa un entero en $[0,7]$. La decodificación en `GeneticAlgorithmSVRVV.decode()` es:

- Código SVR $c_g$: paso real $s_g=-c_g$.
- Código $V_2$: $V_2 = \mathrm{vv\_deadband\_low\_pu} - 0.01c_{V2}$.
- Código $V_4$: $V_4 = \mathrm{vv\_deadband\_high\_pu} + 0.01c_{V4}$.
- Código $Q$: $Q = 0.07c_Q$.

| Gene type | Gene name | Variable | Range/meaning | Control device |
|---|---|---|---|---|
| Discrete | `svr_step_group_i` | SVR voltage reference step | Real evaluator limits to 0 to -7; GA v4 initializes valid codes as -1 to -4 | Step Voltage Regulator |
| Continuous after decoding | `vv_V2_pu` | Low-side Volt-Var knee point | Derived from deadband low minus binary code step | PV inverter |
| Continuous after decoding | `vv_V4_pu` | High-side Volt-Var knee point | Derived from deadband high plus binary code step | PV inverter |
| Continuous after decoding | `vv_Q_ratio` | Reactive power ratio | Limited by minimum power factor in `build_voltvar_curve_6pts()` | PV inverter |

## 4. SVR Control Modeling

Los reguladores de tensión se detectan automáticamente en OpenDSS mediante `self.dss.regcontrols`. La función `BaseDataSVR._detect_and_group_svr()` recorre todos los `RegControl`, almacena sus nombres por fase y los agrupa usando `BaseDataSVR._base_reg_name()`.

La agrupación elimina sufijos de fase `a`, `b` o `c`. Por ejemplo:

```text
creg1a, creg1b, creg1c -> creg1
```

Luego se genera un orden estable en `self.SVR_GroupOrder`, que define el orden de genes del cromosoma. La referencia base de tensión se extrae con `extract_vref_base_by_group()`, que calcula el promedio de `forward_vreg` de las fases pertenecientes a cada grupo.

La aplicación de genes SVR se realiza en `apply_vref_steps_by_group()` mediante:

$$
V_{\mathrm{new},g}=V_{\mathrm{base},g}\times(1+\mathrm{step\_pct}\times s_g)
$$

donde:

- $V_{\mathrm{new},g}$ es la nueva referencia de tensión del grupo $g$.
- $V_{\mathrm{base},g}$ es la referencia original extraída del modelo OpenDSS.
- `step_pct` representa típicamente 1%, por defecto `0.01`.
- $s_g$ es el gen discreto asociado al grupo SVR.

Por lo tanto, el “paso” optimizado por el GA no es directamente el tap mecánico interno del regulador, sino un cambio porcentual aplicado a la referencia `forward_vreg` del `RegControl`. Para `step_pct=0.01`, un gen $s_g=-1$ reduce la referencia de tensión en 1%, $s_g=-2$ la reduce en 2%, y así sucesivamente. Los taps horarios finales son calculados posteriormente por OpenDSS durante el `solve` y se registran en `DF_SVR_Taps_Phase`.

En `evaluate_chromosome()`, los pasos SVR son redondeados, convertidos a enteros y limitados al intervalo `[-7, 0]`. Los valores positivos se saturan a `0`, y valores menores que `-7` se saturan a `-7`.

## 5. Volt-Var Curve Modeling

La curva Volt-Var se construye en `BaseDataSVR.build_voltvar_curve_6pts()`. Los parámetros fijos definidos en `__init__()` son:

- `vv_v1_pu`: punto extremo inferior fijo, por defecto `0.80`.
- `vv_v6_pu`: punto extremo superior fijo, por defecto `1.20`.
- `vv_deadband_low_pu`: límite inferior de banda muerta, por defecto `0.99`.
- `vv_deadband_high_pu`: límite superior de banda muerta, por defecto `1.01`.
- `vv_pf_min`: factor de potencia mínimo, por defecto `0.90`.

La forma metodológica esperada de la curva es:

$$
x=[V_1,V_2,V_3,V_{4,\mathrm{dead}},V_4,V_6]
$$

$$
y=[Q,Q,0,0,-Q,-Q]
$$

Para tensiones bajas, el inversor debería inyectar potencia reactiva. Dentro de la banda muerta, $Q=0$. Para tensiones altas, el inversor absorbe potencia reactiva.

Observación importante del código actual: en `build_voltvar_curve_6pts()`, después de calcular:

```python
y = [q_ratio, q_ratio, 0.0, 0.0, -q_ratio, -q_ratio]
```

la variable `y` es sobrescrita por:

```python
y = [0, 0, 0.0, 0.0, -q_ratio, -q_ratio]
```

Por lo tanto, el comportamiento efectivo de `Base_Data_SVR_VV_GA_ready_v4_export.py` no inyecta potencia reactiva en baja tensión; solamente define absorción reactiva en la región de sobretensión. Esta documentación no modifica el algoritmo, pero deja constancia de la diferencia entre la curva Volt-Var simétrica esperada y la curva efectivamente insertada.

La limitación de $Q$ por factor de potencia se calcula como:

$$
|Q|/P \leq \tan(\arccos(\mathrm{pf}_{\min}))
$$

La inserción en OpenDSS se realiza en `inserir_invcontrol_voltvar_todos_pvs()` mediante:

```text
New XYcurve.<curve_name> npts=6 xarray=[...] yarray=[...]
New InvControl.<inv_name> mode=VOLTVAR voltage_curvex_ref=rated vvc_curve1=<curve_name> RefReactivePower=<...>
```

El método detecta los PVSystems desde `self.PVScenarioNames` y, si no existen, intenta usar `self.dss.pvsystems.names`. El código construye `derlist`, pero en la versión inspeccionada la inclusión explícita de `derlist` está comentada en el comando `New InvControl`.

## 6. OpenDSS Simulation Workflow

La evaluación de un cromosoma con `BaseDataSVR.evaluate_chromosome()` sigue este flujo:

1. Compilar la red base con `iniciar_rede()`.
2. Redirigir opcionalmente `cenario_GD.dss`, si existe.
3. Detectar PVSystems mediante `_load_pv_names()`.
4. Detectar y agrupar SVRs mediante `_detect_and_group_svr()`.
5. Extraer Vref base con `extract_vref_base_by_group()`.
6. Decodificar y aplicar genes SVR con `apply_vref_steps_by_group()`.
7. Construir e insertar la curva Volt-Var con `inserir_invcontrol_voltvar_todos_pvs()`.
8. Ejecutar simulación diaria con `executar_24h()`.
9. Extraer perfiles horarios de tensión, potencia, pérdidas, PV P/Q y taps SVR.
10. Calcular KPIs.
11. Retornar un diccionario de indicadores para la función fitness.

La simulación horaria se realiza dentro de un bucle de 24 horas:

```text
set mode=daily
set hour=h
set controlmode=STATIC
set maxcontroliter=200
set maxiterations=100
set tolerance=0.01
solve
```

La simulación de 24 h permite capturar:

- Variación diaria de carga.
- Variación diaria de generación fotovoltaica.
- Violaciones de tensión transitorias o persistentes.
- Pérdidas acumuladas.
- Cambios en taps y referencias de reguladores.
- Interacción temporal entre generación PV, SVR e InvControl.

## 7. Technical Indicators and KPIs

### 7.1 Voltage profile

Los indicadores de tensión se calculan en `_bus_voltage_min_max_and_violations()` y `_extract_voltage_metrics_system()`. Para cada hora se almacenan:

- `PerfilVmin`: tensión mínima en pu.
- `PerfilVmax`: tensión máxima en pu.
- `PerfilVavg`: tensión promedio en pu.
- `PerfilBusesViol`: número de barras con violación.

La detección de violaciones considera barras de media tensión dentro del rango `mv_kv_min` a `mv_kv_max`, excluye `sourcebus` y compara contra `vpu_limits_pu`.

También se calculan métricas agregadas:

- `NbarrasViol_unique_24h`: número de barras únicas que violaron límites durante las 24 h.
- `NbarrasViol_severity_bus_hours`: severidad acumulada en bus-hours, definida como la suma horaria de barras violadas.

### 7.2 Reverse power flow

La potencia activa total se obtiene desde `self.dss.circuit.total_power` en `_extract_power_losses()`. El perfil firmado se almacena en `PerfilReverseFlow`. Valores negativos de potencia activa en la subestación indican flujo reverso.

En `evaluate_chromosome()` con motor `invcontrol`, el máximo flujo reverso se calcula como:

$$
RPF_{\max}=\max(0,-\min_h P_h)
$$

### 7.3 Transformer loading

El cargamento del transformador se calcula en `_trafo_loading_pct()`:

$$
S=\sqrt{P^2+Q^2}
$$

$$
\mathrm{Loading}(\%)=100\times\frac{S}{S_{\mathrm{base}}}
$$

La base se define mediante `trafo_mva_base`, que por defecto es `60.0` MVA.

### 7.4 Energy losses

Las pérdidas activas se obtienen desde `self.dss.circuit.losses`, convertidas de W a kW y almacenadas en `PerfilPLosses`. La energía diaria perdida se calcula como:

$$
E_{\mathrm{loss}}=\sum_{h=0}^{23} P_{\mathrm{loss},h}\Delta t
$$

con $\Delta t=1$ h. En el código:

```python
self.EnergyLosses_kWh = float(np.sum(np.array(self.PerfilPLosses) * 1.0))
```

### 7.5 PV active and reactive power

La potencia de cada PVSystem se extrae con `_extract_pv_pq_for_names()`, activando cada elemento `PVSystem.<name>` y leyendo `self.dss.cktelement.powers`. Se almacenan perfiles por PV en `DF_PV_PQ` y perfiles agregados:

- `PerfilPV_P_kw`
- `PerfilPV_Q_kvar`
- `PerfilPV_S_kva`

El código almacena P y Q como magnitudes positivas usando `abs(-p1)` y `abs(-q1)`.

## 8. Fitness Function

La función fitness fue localizada en `AG_SVR_VoltVar_Binary_v4.py`, método `GeneticAlgorithmSVRVV.fitness()`. El algoritmo minimiza el fitness, pues usa `np.argmin(fits)` para seleccionar el mejor individuo.

Primero, cada individuo binario se decodifica en un cromosoma real:

$$
x=[s_1,\ldots,s_N,V_2,V_4,Q]
$$

Luego se ejecuta:

```python
kpis = self.base.evaluate_chromosome(...)
```

con `engine="invcontrol"` por defecto. La evaluación retorna, entre otros:

- `NbarrasViol_max`
- `FluxoReverso_max_kW`
- `CargTrafo_max_pct`
- `EnergyLosses_kWh`
- `NbarrasViol_unique_24h`
- `NbarrasViol_severity_bus_hours`

Sin embargo, el fitness implementado en `AG_SVR_VoltVar_Binary_v4.py` usa directamente:

- `NbarrasViol_unique_24h`
- `PerfilPV_Q_kvar` de `BaseDataSVR`

La potencia reactiva se suma en el intervalo horario de generación PV indicado por el código:

```python
q_sum_gen = np.sum(abs(PerfilPV_Q_kvar[7:19]))
```

La función fitness efectiva es:

$$
F(x)=w_q\sum_{h=7}^{18}|Q_{\mathrm{PV},h}(x)|+
\lambda_v\max(0,N_{\mathrm{viol,unique}}(x))
$$

donde:

- $w_q$ corresponde a `GAConfig.w_q_mean`, por defecto `1.0`.
- $\lambda_v$ corresponde a `GAConfig.penalty_voltage_per_bus`, por defecto `1e5`.
- $N_{\mathrm{viol,unique}}$ corresponde a `NbarrasViol_unique_24h`.

Además, existen penalizaciones duras:

- `penalty_invalid = 1e8` para cromosomas descartados antes de simular.
- `penalty_sim_fail = 5e7` si falla la simulación.

No se observó normalización de KPIs en la función fitness actual. Tampoco se observó uso directo de pérdidas, flujo reverso o cargamento del transformador dentro de `fitness()`, aunque esos KPIs son calculados por `BaseDataSVR.evaluate_chromosome()` y pueden incorporarse en la formulación final del artículo.

## 9. Genetic Algorithm Operators

Los operadores del GA están implementados en `AG_SVR_VoltVar_Binary_v4.py`.

### 9.1 Parámetros del GA

La configuración se define en `GAConfig`:

| Parameter | Default value | Meaning |
|---|---:|---|
| `population_size` | 20 | Número de individuos por generación |
| `generations` | 20 | Número máximo de generaciones |
| `crossover_rate` | 0.9 | Probabilidad de crossover |
| `mutation_rate` | 0.01 | Probabilidad de mutación por bit |
| `elitism` | `True` | Preserva el mejor individuo de la generación |
| `seed` | 1234 | Semilla aleatoria |
| `engine` | `invcontrol` | Motor de evaluación |
| `controlmode` | `STATIC` | Modo de control OpenDSS |
| `step_pct` | 0.01 | Paso porcentual de Vref SVR |

En el bloque `__main__` de `AG_SVR_VoltVar_Binary_v4.py` se configuran valores de ejemplo `population_size=10` y `generations=10`. Para resultados científicos, estos parámetros deben confirmarse en el experimento final.

### 9.2 Inicialización de población

La población inicial se genera en `_random_individual()`. El método crea genes enteros y luego los convierte a bits:

- Genes SVR: aleatorios entre `1` y `4`, equivalentes a pasos `-1` a `-4`.
- Código `V2`: aleatorio entre `2` y `7`.
- Código `V4`: aleatorio entre `2` y `7`.
- Código `Q`: aleatorio entre `0` y `7`.

Esto sesga la población inicial hacia regiones consideradas más estables, reduciendo cromosomas que podrían causar problemas de convergencia.

### 9.3 Selección

La selección se realiza mediante torneo dentro de `run()`:

```text
tournament_select(k=3):
    choose 3 random candidates
    sort candidates by fitness
    return candidate with minimum fitness
```

Este operador favorece individuos de menor fitness, manteniendo presión selectiva sin eliminar completamente diversidad.

### 9.4 Crossover

El crossover se implementa en `_one_point_crossover()`:

```text
if random() > crossover_rate:
    return copies of parents
choose crossover point pt in [1, n_bits-1]
child1 = p1[:pt] + p2[pt:]
child2 = p2[:pt] + p1[pt:]
```

El operador actúa sobre el cromosoma binario completo, por lo que el punto de cruce puede ocurrir dentro de un gen de 3 bits. Esto aumenta diversidad, aunque puede romper bloques de codificación de un mismo gen.

Resumen operativo del GA: en cada generación, los individuos son evaluados mediante simulación OpenDSS y ordenados implícitamente por su valor de fitness. La selección de padres se realiza por torneo con tres candidatos, favoreciendo soluciones de menor fitness. La recombinación usa crossover de un punto sobre la cadena binaria completa; no se observó crossover de dos puntos en el código inspeccionado. Después, la mutación aplica inversión bit a bit con probabilidad `mutation_rate`, y el elitismo conserva el mejor individuo de la generación cuando `elitism=True`.

### 9.5 Mutación

La mutación se implementa en `_mutate()` como flip bit a bit:

```text
for each bit:
    if random() < mutation_rate:
        bit = 1 - bit
```

Este operador permite explorar regiones no presentes en la población inicial, incluyendo códigos que después pueden ser penalizados por reglas de validez.

### 9.6 Elitismo

El elitismo se aplica en `run()`:

```python
if self.cfg.elitism:
    new_pop.append(pop[best_idx][:])
```

Esto preserva el mejor individuo de la generación actual en la siguiente población, evitando pérdida de la mejor solución encontrada por fluctuaciones de crossover o mutación.

### 9.7 Criterio de parada

El criterio de parada implementado es un número fijo de generaciones:

```python
for gen in range(self.cfg.generations):
```

No se observó criterio adicional por convergencia, tolerancia, estancamiento o tiempo máximo.

### 9.8 Penalizaciones y descarte rápido

El método `_is_hard_invalid()` descarta cromosomas sin simular cuando:

- Existe algún código SVR igual a `0`.
- Existe algún código SVR mayor o igual a `5`.
- `V2_code` pertenece a `{0,1}`.
- `V4_code` pertenece a `{0,1}`.

Estas reglas reducen evaluaciones costosas y evitan combinaciones asociadas a problemas de convergencia. Metodológicamente, representan restricciones duras del espacio de búsqueda.

## 10. Complete Algorithm Workflow

**Algorithm 1: Genetic Algorithm for Coordinated SVR and Volt-Var Optimization**

Input:

- OpenDSS master file.
- PV scenario file `cenario_GD.dss`.
- Voltage limits.
- SVR groups.
- GA parameters.
- Daily load and PV profiles.

Output:

- Best chromosome.
- Optimized SVR Vref steps.
- Optimized Volt-Var curve.
- Technical KPIs.

Pseudocode:

```text
1. Compile OpenDSS network.
2. Detect SVR groups and PV systems.
3. Generate initial population.
4. For each generation:
   a. For each chromosome:
      i. Decode binary genes.
      ii. Apply hard-validity rules.
      iii. If valid, reset and compile network.
      iv. Decode SVR genes.
      v. Decode Volt-Var genes.
      vi. Apply SVR settings.
      vii. Insert Volt-Var curve.
      viii. Run 24-hour power flow.
      ix. Extract KPIs.
      x. Compute fitness.
   b. Store best iteration, median and global best fitness.
   c. Select parents by tournament.
   d. Apply one-point crossover.
   e. Apply bit-flip mutation.
   f. Preserve elite individual if enabled.
5. Return best solution.
```

## 11. Data Flow and File Generation

El flujo de datos involucra archivos OpenDSS, archivos auxiliares para PyConsensus y archivos CSV de resultados.

| File | Role |
|---|---|
| DSS master file | Archivo principal OpenDSS compilado por `iniciar_rede()` |
| `cenario_GD.dss` | Escenario opcional de generación distribuida redirigido después del master |
| `DADOS_VCR.txt` | Archivo exportado por `export_dados_vcr_txt()` con reguladores, Vref y taps horarios |
| `RED_MED.txt` | Archivo exportado por `export_redmed_txt()` con recursos energéticos distribuidos y mediciones |
| `DADOS_PV.csv` | Archivo requerido por `run_pyconsensus_T2()` para ejecutar PyConsensus |
| `summary_24h.csv` | KPIs horarios exportados desde `self.Data` |
| `voltages_buses_pu.csv` | Tensiones promedio por barra y hora desde `DF_TensionBarras` |
| `pv_pq_24h.csv` | Potencias activa/reactiva de PVSystems desde `DF_PV_PQ` |
| `svr_taps_24h.csv` | Taps horarios por fase SVR desde `DF_SVR_Taps_Phase` |
| `svr_vreg_24h.csv` | Referencias horarias por fase SVR desde `DF_SVR_Vreg_Phase` |
| `meta.txt` | Métricas escalares y configuración de la simulación |

Los CSV se generan con `export_simulation_results()` en:

```text
<folder_of_DSS_master>/Resultados_BaseData/<scenario_tag>_<timestamp>/
```

si `overwrite=False`, o en:

```text
<folder_of_DSS_master>/Resultados_BaseData/<scenario_tag>/
```

si `overwrite=True`.

## 12. Baseline Scenario

La función `BaseDataSVR.run_initial_state()` ejecuta la red en su estado natural:

- Compila o reinicia la red si `reset_network=True`.
- No modifica referencias SVR.
- No inserta una nueva curva `InvControl`.
- Ejecuta `executar_24h()`.
- Guarda copias baseline de `Data`, `DF_TensionBarras`, `DF_PV_PQ` y `DF_SVR_Taps_Phase`.

El baseline es esencial para el artículo porque permite comparar:

- Reducción de problemas de tensión.
- Reducción de flujo reverso.
- Impacto en pérdidas eléctricas.
- Cambios de cargamento del transformador.
- Cambios en operación de taps SVR.
- Perfil PV P/Q antes y después del control optimizado.

## 13. Results Expected for IEEE Paper

Tablas sugeridas:

1. GA parameter settings.
2. Chromosome structure.
3. Baseline vs optimized KPIs.
4. Best chromosome found.
5. Optimized Volt-Var curve points.
6. SVR Vref changes by group.
7. Energy losses and reverse flow comparison.

Figuras sugeridas:

1. Fitness evolution.
2. Voltage profile before and after optimization.
3. Number of voltage violations over 24 h.
4. Reverse power flow profile.
5. Transformer loading profile.
6. PV active/reactive power profile.
7. Optimized Volt-Var curve.
8. SVR tap positions over 24 h.

El archivo `AG_SVR_VoltVar_Binary_v4.py` ya incluye métodos para graficar la evolución (`plot_evolution()`) y la mejor curva Volt-Var (`plot_best_voltvar_curve()`). Las gráficas de perfiles eléctricos están delegadas en `BaseDataPlotter_SVR`, importado bajo demanda por `BaseDataSVR._get_plotter()`.

## 14. Methodological Contribution

La contribución metodológica del enfoque consiste en integrar control coordinado de dispositivos de red e inversores inteligentes dentro de un proceso de optimización basado en simulación. El método combina:

- Control coordinado entre SVR y funciones Volt-Var de inversores fotovoltaicos.
- Representación cromosómica mixta, con genes discretos para SVR y genes continuos decodificados para Volt-Var.
- Evaluación mediante flujo de potencia temporal diario de 24 h.
- Integración entre algoritmo genético y OpenDSS mediante `py_dss_interface`.
- Extracción sistemática de KPIs técnicos para orientar la búsqueda.
- Posible extensión a redes de distribución con diferentes niveles de penetración fotovoltaica.

Desde el punto de vista científico, el método permite evaluar configuraciones de control no solamente en un punto operativo, sino sobre un horizonte diario completo, capturando variaciones de carga, generación y actuación de controles.

## 15. Limitations and Pending Improvements

Las siguientes limitaciones fueron observadas en los archivos inspeccionados:

- `AG_SVR_VoltVar_Binary_v4.py` importa `BaseDataSVR` desde `Base_Data_SVR_VV_GA_ready_v3.py`, no desde `Base_Data_SVR_VV_GA_ready_v4_export.py`. Para reproducibilidad del paper, debe confirmarse qué versión será usada en los experimentos finales.
- La función fitness actual no usa directamente pérdidas, flujo reverso ni cargamento del transformador, aunque esos indicadores sí son calculados por `BaseDataSVR`.
- No hay normalización de KPIs en la función fitness actual.
- La curva Volt-Var documentada como simétrica es sobrescrita en el código efectivo para eliminar inyección reactiva en baja tensión.
- El comando `New InvControl` no incluye explícitamente `derlist` porque esa parte está comentada; se debe verificar cómo OpenDSS asocia el control a los PVSystems en la versión usada.
- No se observó criterio de parada por convergencia o estancamiento.
- No se observó análisis estadístico con múltiples semillas del GA.
- No se observaron tiempos computacionales registrados.
- Deben evaluarse escenarios adicionales de penetración PV.
- Sería útil comparar con otros algoritmos como PSO, NSGA-II o WOA.
- Debe validarse la estabilidad del `InvControl`, especialmente frente a límites de iteración de control.

## 16. Draft Text for IEEE Methodology Section

This work proposes a simulation-based genetic algorithm for coordinated voltage control in distribution networks with high photovoltaic penetration. The optimization problem is formulated as the search for a control vector composed of voltage-reference adjustments for step voltage regulators and Volt-Var parameters for photovoltaic smart inverters. Let $x=[s_1,\ldots,s_N,V_2,V_4,Q]$ denote a candidate solution, where $s_g$ is the discrete reference-voltage step assigned to the $g$-th regulator group, and $V_2$, $V_4$, and $Q$ define the inverter Volt-Var characteristic.

For each candidate solution, the OpenDSS network is recompiled and the photovoltaic scenario is loaded. RegControl devices are automatically detected and grouped by regulator name, so that phase-specific regulators belonging to the same physical device share a common decision variable. The regulator reference voltage is modified according to $V_{\mathrm{new},g}=V_{\mathrm{base},g}(1+\Delta s_g)$, where $V_{\mathrm{base},g}$ is obtained from the original OpenDSS model and $\Delta$ is the percentage step size. The Volt-Var curve is then constructed from fixed voltage endpoints, a fixed deadband, and the optimized knee points and reactive power ratio. The curve is inserted into OpenDSS using an XYCurve and an InvControl operating in VOLTVAR mode.

The fitness evaluation is performed through a 24-hour daily power-flow simulation. At each hour, OpenDSS solves the circuit under static control mode and the algorithm extracts voltage profiles, substation active and reactive power, active losses, transformer loading, photovoltaic active and reactive power, and regulator tap positions. Voltage violations are quantified both as the maximum number of violating buses and as the number of unique buses with violations over the day. Reverse power flow is identified from negative active power at the substation. Daily energy losses are computed by integrating hourly active losses.

The genetic algorithm uses a 3-bit binary encoding per gene. The initial population is randomly generated within predefined feasible regions. Tournament selection with three candidates is applied to choose parents, one-point crossover recombines the complete binary strings, bit-flip mutation preserves exploration capability, and elitism retains the best solution of each generation when enabled. The SVR gene does not directly impose the mechanical tap position; instead, it changes the regulator voltage reference according to

$$
V_{\text{new},g}=V_{\text{base},g}\left(1+\Delta s_g\right),
$$

where $V_{\text{new},g}$ is the adjusted voltage reference of regulator group $g$, $V_{\text{base},g}$ is the original voltage reference extracted from OpenDSS, $s_g$ is the decoded SVR step, and $\Delta=0.01$ in the default configuration. OpenDSS subsequently determines the hourly tap positions during the power-flow solution. The implemented fitness minimizes photovoltaic reactive power usage during the main generation interval while penalizing voltage violations. Additional technical indicators, including reverse power flow, transformer loading, and energy losses, are retained for post-processing and can be incorporated into a weighted objective function in the final experimental formulation.

## 17. Checklist for Manuscript Preparation

- [ ] Definir función fitness final.
- [ ] Confirmar parámetros del AG.
- [ ] Confirmar red de prueba usada.
- [ ] Confirmar escenarios PV.
- [ ] Exportar resultados finales.
- [ ] Generar figuras.
- [ ] Preparar tablas.
- [ ] Comparar baseline vs optimized.
- [ ] Redactar metodología.
- [ ] Redactar resultados.
- [ ] Redactar conclusiones.

## Voltage Violation Penalty

The penalty associated with buses operating outside the admissible voltage limits is defined as:

$$
P_{\mathrm{V}}(x)=\lambda_{\mathrm{V}}\,N_{\mathrm{viol}}(x)
$$

where $P_{\mathrm{V}}(x)$ is the penalty added to the fitness function for a candidate solution $x$, $\lambda_{\mathrm{V}}$ is the voltage violation penalty factor, and $N_{\mathrm{viol}}(x)$ is the number of medium-voltage buses that present at least one voltage violation during the 24-hour daily simulation.

A bus is considered to be in violation when its voltage is outside the admissible operating limits in at least one hour of the day. This condition can be expressed as:

$$
V_{b,h}(x)<V_{\mathrm{min}}
\quad \mathrm{or} \quad
V_{b,h}(x)>V_{\mathrm{max}}
$$

where $V_{b,h}(x)$ is the voltage magnitude of bus $b$ at hour $h$ for candidate solution $x$. In this formulation, $V_{\mathrm{min}}$ and $V_{\mathrm{max}}$ represent the lower and upper voltage limits, respectively. These values are defined as input parameters of the model and can therefore be modified according to the regulatory, technical, or experimental criterion adopted in each case study.

The voltage limits considered in the simulations are $V_{\mathrm{min}}$ and $V_{\mathrm{max}}$. Therefore, any medium-voltage bus operating below $V_{\mathrm{min}}$ or above $V_{\mathrm{max}}$ is outside the admissible voltage range. The voltage violation penalty is applied when at least one bus violates these limits during the 24-hour simulation. This is important because the control strategy must be effective over the entire daily operation, including periods of high photovoltaic generation, low demand, high demand, and absence of solar generation.

This penalty is intended to prevent the genetic algorithm from selecting solutions that may reduce inverter reactive power effort or improve other operating indicators but produce inadmissible voltage conditions in the network. Since $\lambda_{\mathrm{V}}$ is assigned a sufficiently high value, solutions with voltage violations receive a high fitness value and therefore have a lower probability of being selected in subsequent generations. In this way, the algorithm prioritizes the operational feasibility of the system, ensuring that the voltages of medium-voltage buses remain within the admissible interval defined by $V_{\mathrm{min}}$ and $V_{\mathrm{max}}$ throughout the 24-hour evaluation.
