# CODEX Project Review: Genetic Algorithm for Volt-Var, OLTC and SVR Voltage Control

## 1. General project overview

El proyecto implementa un flujo de optimización para control coordinado de tensión en redes de distribución con alta penetración fotovoltaica, usando OpenDSS mediante `py_dss_interface` y un algoritmo genético binario. La lógica central combina:

- Reguladores de tensión modelados como `RegControl` en OpenDSS, identificados en el código como SVR.
- Inversores fotovoltaicos con control Volt-Var usando `InvControl`.
- Simulaciones diarias de 24 horas con `set mode=daily`.
- Evaluación de cada cromosoma mediante KPIs eléctricos: violaciones de tensión, flujo reverso, cargamento del transformador, pérdidas y potencia P/Q de PVSystems.
- Algoritmo genético binario con codificación de 3 bits por gen, selección por torneo, crossover de un punto, mutación bit a bit y elitismo.

El objetivo práctico del proyecto es encontrar una configuración de control que reduzca el uso de potencia reactiva de inversores y evite violaciones de tensión. El código también calcula indicadores adicionales que pueden ser incorporados a una función fitness más completa.

Sobre OLTC: en los archivos inspeccionados no aparece una clase, variable o función explícita llamada `OLTC`. El control de reguladores se implementa de forma genérica sobre todos los `RegControl` detectados. Por lo tanto, si el OLTC al inicio del alimentador está representado en OpenDSS como un `RegControl`, el código podría tratarlo dentro del mismo conjunto de grupos SVR. TODO: confirmar en el archivo DSS master si el OLTC está incluido como `RegControl` y si debe separarse metodológicamente de los SVR aguas abajo.

## 2. Python files detected

Se encontraron ocho archivos Python propios del proyecto en la raíz. No se consideran archivos dentro de `.venv`.

| Archivo | Rol probable | Estado | Uso directo por otros archivos | Contenido relevante |
|---|---|---|---|---|
| `AG_SVR_VoltVar_Binary.py` | Primera versión del algoritmo genético binario | Antigua | Importa `Base_Data_SVR_VV_GA_ready.BaseDataSVR` | `GAConfig`, `BinaryCodec3`, `GeneticAlgorithmSVRVV`, fitness, operadores GA, plots |
| `AG_SVR_VoltVar_Binary_v2.py` | Segunda versión del GA | Intermedia | Importa `Base_Data_SVR_VV_GA_ready_v2.BaseDataSVR` | Similar a la versión base, con verificación adicional de métricas de violación |
| `AG_SVR_VoltVar_Binary_v3.py` | Tercera versión del GA | Intermedia avanzada | Importa `Base_Data_SVR_VV_GA_ready_v3.BaseDataSVR` | Cambia el objetivo de Q media 24 h a suma de Q en ventana de generación |
| `AG_SVR_VoltVar_Binary_v4.py` | Versión más reciente del GA | Candidata final | Importa `Base_Data_SVR_VV_GA_ready_v4_export.BaseDataSVR` | GA completo, reglas de descarte, fitness, operadores, plots y corrida best |
| `Base_Data_SVR_VV_GA_ready.py` | Motor inicial de simulación OpenDSS para el GA | Antigua | Usado por `AG_SVR_VoltVar_Binary.py` | Compilación OpenDSS, evaluación de cromosomas, SVR, Volt-Var, PyConsensus |
| `Base_Data_SVR_VV_GA_ready_v2.py` | Motor de simulación v2 | Intermedia | Usado por `AG_SVR_VoltVar_Binary_v2.py` | Añade métricas agregadas de violaciones 24 h frente a la versión base |
| `Base_Data_SVR_VV_GA_ready_v3.py` | Motor de simulación v3 | Intermedia avanzada | Usado por `AG_SVR_VoltVar_Binary_v3.py`; versiones previas de `v4` pudieron importarlo | Corrige flujo reverso en `evaluate_chromosome`, cambia curva Volt-Var efectiva |
| `Base_Data_SVR_VV_GA_ready_v4_export.py` | Motor de simulación/exportación más reciente | Candidata final | Usado por `AG_SVR_VoltVar_Binary_v4.py` | Agrega exportación de resultados `summary_24h.csv`, `meta.txt`, etc. |

No se encontró un archivo `BaseDataPlotter_SVR.py` dentro de este directorio, aunque los `Base_Data_*` intentan importarlo bajo demanda en `_get_plotter()`. Tampoco se encontró un módulo `PyConsensus` local en este directorio; el código lo trata como dependencia externa o local opcional.

## 3. Identification of the final GA version

El archivo que parece contener la versión final del algoritmo genético es `AG_SVR_VoltVar_Binary_v4.py`.

Justificación:

- Contiene la clase principal `GeneticAlgorithmSVRVV`.
- Define `GAConfig` con `population_size`, `generations`, `crossover_rate`, `mutation_rate`, `elitism`, `seed`, `engine`, `controlmode`, penalizaciones y peso `w_q_mean`.
- Usa codificación binaria mediante `BinaryCodec3`, con 3 bits por gen.
- Implementa `decode()` para convertir códigos binarios en pasos SVR y parámetros Volt-Var.
- Implementa `fitness()` y llama a `self.base.evaluate_chromosome()`.
- Usa selección por torneo, crossover de un punto, mutación bit a bit y elitismo en `run()`.
- Genera gráficas con `plot_evolution()` y `plot_best_voltvar_curve()`.
- En el bloque `__main__`, ejecuta baseline, corre el GA, grafica evolución, imprime mejor cromosoma y reevalúa la mejor solución con plots.
- Importa el motor más reciente: `from Base_Data_SVR_VV_GA_ready_v4_export import BaseDataSVR`.

El motor OpenDSS asociado a la versión final parece ser `Base_Data_SVR_VV_GA_ready_v4_export.py`, porque es la versión con sufijo más reciente y añade `export_simulation_results()`.

Nivel de certeza: alto para el GA final (`AG_SVR_VoltVar_Binary_v4.py`) y alto para el motor asociado (`Base_Data_SVR_VV_GA_ready_v4_export.py`). TODO: confirmar con el usuario si `v4_export` es oficialmente la versión de paper o si existe otra versión fuera de esta carpeta.

## 4. Comparison between old and final versions

### 4.1 Línea `AG_SVR_VoltVar_Binary*`

La familia `AG_SVR_VoltVar_Binary*.py` mantiene la misma arquitectura básica: `GAConfig`, `BinaryCodec3`, `GeneticAlgorithmSVRVV`, `fitness()`, `_random_individual()`, `_one_point_crossover()`, `_mutate()` y `run()`.

Diferencias principales:

| Cambio | Archivo(s) | Importancia técnica | Categoría |
|---|---|---|---|
| Cambio del módulo BaseData importado | `AG_SVR_VoltVar_Binary.py` -> base; `v2` -> base v2; `v3` -> base v3; `v4` -> `v4_export` | Cada versión del GA queda acoplada a una versión distinta del motor OpenDSS | Arquitectura |
| Fitness basado en Q media absoluta | `AG_SVR_VoltVar_Binary.py`, `AG_SVR_VoltVar_Binary_v2.py` | Minimiza `mean(abs(PerfilPV_Q_kvar))` sobre 24 h | Fitness |
| Fitness basado en suma de Q durante generación | `AG_SVR_VoltVar_Binary_v3.py`, `v4.py` | Cambia el objetivo a una ventana horaria asociada a generación PV | Fitness |
| Ventana horaria cambia de `[7:18]` a `[7:19]` | `v3.py` usa `[7:18]`; `v4.py` usa `[7:19]` | En Python, `[7:19]` incluye horas 7 a 18; parece corregir el comentario de incluir posiciones 7..18 | Fitness |
| Reglas de descarte duro más explícitas | `v4.py` | Penaliza SVR code 0, SVR code >= 5, V2/V4 code en `{0,1}` antes de simular | Convergencia/OpenDSS |
| Verificación adicional del mejor cromosoma | `v2.py`, `v3.py`, `v4.py` | Reevalúa el mejor global para imprimir violaciones únicas y severidad | Resultados |

### 4.2 Línea `Base_Data_SVR_VV_GA_ready*`

La familia `Base_Data_SVR_VV_GA_ready*.py` mantiene la clase `BaseDataSVR`, encargada de conectar con OpenDSS, detectar dispositivos, evaluar cromosomas y exportar datos auxiliares.

Diferencias principales:

| Cambio | Archivo(s) | Importancia técnica | Categoría |
|---|---|---|---|
| Métricas agregadas de violaciones 24 h | Aparecen desde `Base_Data_SVR_VV_GA_ready_v2.py` | Agrega `NbarrasViol_unique_24h` y `NbarrasViol_severity_bus_hours` | KPIs/Fitness |
| Cálculo de flujo reverso como magnitud de potencia negativa | `Base_Data_SVR_VV_GA_ready_v3.py` y `v4_export.py` en `evaluate_chromosome()` | Usa `max(0, -min(PerfilReverseFlow))`, más coherente con flujo reverso | KPIs |
| Curva Volt-Var deja de inyectar Q en baja tensión | `v3.py` y `v4_export.py` | La curva efectiva usa `[0, 0, 0, 0, -Q, -Q]` | Volt-Var |
| Exportación organizada de resultados | Solo `Base_Data_SVR_VV_GA_ready_v4_export.py` | Agrega `export_simulation_results()` con CSVs y `meta.txt` | Resultados |
| `datetime` importado | `v4_export.py` | Necesario para carpetas con timestamp | Exportación |

## 5. Current architecture of the final algorithm

La arquitectura final se distribuye entre dos archivos:

- `AG_SVR_VoltVar_Binary_v4.py`: capa de optimización.
- `Base_Data_SVR_VV_GA_ready_v4_export.py`: capa de simulación, KPIs y exportación.

Flujo principal:

1. `AG_SVR_VoltVar_Binary_v4.py` define `GAConfig`.
2. Se crea `BaseDataSVR` con ruta DSS, redirección de escenario GD, límites de tensión y configuración de plots.
3. `base.run_initial_state()` ejecuta baseline.
4. `GeneticAlgorithmSVRVV.__init__()` llama a `base.iniciar_rede()` y obtiene `SVR_GroupOrder`.
5. El GA crea una población binaria inicial.
6. Cada individuo se decodifica con `decode()`.
7. El cromosoma real se envía a `BaseDataSVR.evaluate_chromosome()`.
8. `BaseDataSVR` recompila la red, aplica SVR, inserta Volt-Var y ejecuta 24 h.
9. El GA calcula fitness.
10. `run()` aplica selección, crossover, mutación y elitismo.
11. Se almacenan historiales `hist_best_iter`, `hist_best_global` y `hist_median`.
12. Se grafican evolución y curva Volt-Var.
13. La mejor solución se reevalúa con plots activados.

Componentes:

- Configuración del GA: `GAConfig`.
- Inicialización de población: `_random_individual()`.
- Codificación binaria: `BinaryCodec3`.
- Decodificación: `GeneticAlgorithmSVRVV.decode()`.
- Modelado de OLTC: TODO; no aparece explícitamente. Si el OLTC es `RegControl`, se agrupa junto con SVR.
- Modelado de SVR: `_detect_and_group_svr()`, `extract_vref_base_by_group()`, `apply_vref_steps_by_group()`.
- Curva Volt-Var: `build_voltvar_curve_6pts()` e `inserir_invcontrol_voltvar_todos_pvs()`.
- Evaluación de cromosomas: `BaseDataSVR.evaluate_chromosome()`.
- Ejecución OpenDSS: `iniciar_rede()` y `executar_24h()`.
- Fitness: `GeneticAlgorithmSVRVV.fitness()`.
- Selección: torneo dentro de `run()`.
- Crossover: `_one_point_crossover()`.
- Mutación: `_mutate()`.
- Elitismo: bloque `if self.cfg.elitism`.
- Resultados: `export_simulation_results()` en `Base_Data_SVR_VV_GA_ready_v4_export.py`.
- Gráficos: `plot_evolution()`, `plot_best_voltvar_curve()` y delegación a `BaseDataPlotter_SVR` si está disponible.

## 6. Chromosome encoding

La codificación final es binaria con 3 bits por gen, implementada por `BinaryCodec3` en `AG_SVR_VoltVar_Binary_v4.py`.

Estructura:

```text
[SVR_group_1, SVR_group_2, ..., SVR_group_N, V2_code, V4_code, Q_code]
```

Cada gen entero se obtiene desde 3 bits:

```text
000 -> 0
001 -> 1
...
111 -> 7
```

La longitud total es:

$$
n_{\mathrm{bits}}=3(N+3)
$$

donde $N$ es el número de grupos SVR detectados automáticamente.

Decodificación en `GeneticAlgorithmSVRVV.decode()`:

- `svr_codes = genes[:self.n_groups]`
- `steps = [-int(c) for c in svr_codes]`
- `V2 = base.vv_deadband_low_pu - cfg.dv_pu * V2_code`
- `V4 = base.vv_deadband_high_pu + cfg.dv_pu * V4_code`
- `Q = cfg.dq_step * Q_code`

Con valores por defecto:

- `cfg.dv_pu = 0.01`.
- `cfg.dq_step = 0.07`.
- `base.vv_deadband_low_pu = 0.99`.
- `base.vv_deadband_high_pu = 1.01`.

Ejemplo conceptual:

```text
SVR code = 2 -> SVR step = -2
V2 code = 3  -> V2 = 0.99 - 0.01*3 = 0.96 pu
V4 code = 2  -> V4 = 1.01 + 0.01*2 = 1.03 pu
Q code = 6   -> Q = 0.07*6 = 0.42
```

El paso SVR no impone directamente el tap físico del regulador. El valor decodificado se usa como cambio porcentual de la referencia `forward_vreg`:

$$
V_{\mathrm{new},g}=V_{\mathrm{base},g}(1+\mathrm{step\_pct}\,s_g)
$$

con `step_pct=0.01`. Luego OpenDSS calcula los taps horarios durante `solve`.

OLTC: no se encontró una decodificación separada para OLTC. TODO: si el OLTC debe ser una variable de decisión independiente, falta distinguirlo de los grupos SVR o agregar un gen específico.

Restricciones:

- En `evaluate_chromosome()`, los pasos SVR se saturan al rango `[-7, 0]`.
- En `_is_hard_invalid()`, `svr_code == 0` y `svr_code >= 5` son inválidos si existen grupos SVR.
- `V2_code` y `V4_code` en `{0,1}` son inválidos por estabilidad.
- En `build_voltvar_curve_6pts()`, `V2` y `V4` se limitan para mantener separación mínima con la banda muerta.
- `Q` se limita por factor de potencia mínimo `vv_pf_min` mediante `tan(acos(pf_min))`.

## 7. Fitness function

La función fitness final está en `AG_SVR_VoltVar_Binary_v4.py`, método `GeneticAlgorithmSVRVV.fitness()`.

Indicadores usados directamente:

- `PerfilPV_Q_kvar`, leído desde `self.base` después de `evaluate_chromosome()`.
- `NbarrasViol_unique_24h`, retornado por `BaseDataSVR.evaluate_chromosome()`.

Fitness efectivo:

$$
F(x)=w_q\sum_{h=7}^{18}|Q_{\mathrm{PV},h}(x)|+\lambda_{\mathrm{V}}N_{\mathrm{viol}}(x)
$$

donde:

- `w_q = GAConfig.w_q_mean`, por defecto `1.0`.
- `lambda_V = GAConfig.penalty_voltage_per_bus`, por defecto `1e5`.
- `N_viol(x)` corresponde a `NbarrasViol_unique_24h`.
- La suma se implementa como `q_arr[7:19]`, que en Python incluye horas 7 a 18.

Penalizaciones:

- `penalty_invalid = 1e8` para cromosomas descartados por `_is_hard_invalid()`.
- `penalty_sim_fail = 5e7` si `evaluate_chromosome()` lanza excepción.
- `penalty_voltage_per_bus = 1e5` multiplicado por barras únicas con violación.

Indicadores calculados pero no usados directamente en fitness:

- `NbarrasViol_max`.
- `FluxoReverso_max_kW`.
- `CargTrafo_max_pct`.
- `EnergyLosses_kWh`.
- `NbarrasViol_severity_bus_hours`.

No se observó normalización de indicadores. Tampoco se observó una función multiobjetivo o suma ponderada que combine pérdidas, flujo reverso y cargamento. TODO: definir si el fitness final del paper debe incluir estos indicadores y cómo normalizarlos.

## 8. OpenDSS simulation flow

El flujo OpenDSS final se encuentra en `Base_Data_SVR_VV_GA_ready_v4_export.py`.

1. `iniciar_rede()` crea `py_dss_interface.DSS()`.
2. Compila el master DSS con:

```text
compile [<master_path>]
```

3. Si `enable_cenario_gd_redirect=True`, busca y redirige `cenario_GD.dss` u otras variantes de nombre.
4. `_load_pv_names()` detecta PVSystems, primero parseando recursivamente el escenario DSS y luego usando `self.dss.pvsystems.names` como fallback.
5. `_detect_and_group_svr()` detecta `RegControl` y agrupa nombres por fase, por ejemplo `creg1a`, `creg1b`, `creg1c` -> `creg1`.
6. `extract_vref_base_by_group()` guarda la referencia base `forward_vreg`.
7. `evaluate_chromosome()` redondea y limita pasos SVR, luego llama a `apply_vref_steps_by_group()`.
8. `apply_vref_steps_by_group()` modifica `self.dss.regcontrols.forward_vreg`.
9. `inserir_invcontrol_voltvar_todos_pvs()` crea `XYCurve` e `InvControl`.
10. `executar_24h()` simula 24 horas:

```text
set mode=daily
set hour=h
set controlmode=STATIC
set maxcontroliter=200
set maxiterations=100
set tolerance=0.01
solve
```

KPIs extraídos:

- Tensiones mínima, máxima y promedio.
- Barras con violación por hora.
- Barras únicas con violación en 24 h.
- Severidad bus-hours.
- Potencia activa/reactiva en subestación.
- Pérdidas activas.
- Flujo reverso firmado.
- Cargamento del transformador.
- Potencia P/Q/S agregada de PVSystems.
- Taps y Vreg por fase de SVR.

Archivos auxiliares exportados durante `executar_24h()`:

- `DADOS_VCR.txt`.
- `RED_MED.txt`.

Motor alternativo:

- `evaluate_chromosome(engine="pyconsensus")` ejecuta `run_pyconsensus_T2()`, requiere `DADOS_PV.csv`, `DADOS_VCR.txt` y `RED_MED.txt`.

## 9. Results and exported files

`Base_Data_SVR_VV_GA_ready_v4_export.py` contiene `export_simulation_results()`, que exporta resultados de la última simulación.

| Archivo | Contenido |
|---|---|
| `summary_24h.csv` | Tabla horaria `self.Data`: Vmin, Vmax, Vavg, P/Q total, pérdidas, flujo reverso, cargamento, violaciones, PV P/Q/S |
| `voltages_buses_pu.csv` | Perfiles horarios de tensión promedio por barra de media tensión |
| `pv_pq_24h.csv` | Potencia activa y reactiva por PVSystem y hora |
| `svr_taps_24h.csv` | Taps horarios por fase/regulador |
| `svr_vreg_24h.csv` | Referencias `forward_vreg` horarias por fase/regulador |
| `meta.txt` | Ruta DSS, límites de tensión, rango MV, grupos SVR, violaciones agregadas, pérdidas y potencia mínima en subestación |
| `DADOS_VCR.txt` | Archivo auxiliar con reguladores, Vref y taps para PyConsensus |
| `RED_MED.txt` | Archivo auxiliar con recursos energéticos distribuidos y mediciones para PyConsensus |

Gráficos:

- `plot_evolution()` muestra best iteration, best global y mediana por generación.
- `plot_best_voltvar_curve()` muestra la curva Volt-Var del mejor individuo.
- `plot_requested()` delega perfiles de tensión, potencia, pérdidas, flujo reverso, cargamento, PV y taps a `BaseDataPlotter_SVR`.

No se observó exportación automática de figuras a archivo (`savefig`) ni generación de `final_report.txt`. TODO: decidir si estos resultados deben guardarse automáticamente para el paper.

## 10. Problems, inconsistencies or duplicated code

| Archivo | Línea/función aproximada | Problema | Riesgo | Recomendación |
|---|---|---|---|---|
| Todos los `AG_SVR_VoltVar_Binary*` | Archivo completo | Hay cuatro versiones muy similares del GA en la raíz | Confusión sobre cuál ejecutar; mantenimiento duplicado | Marcar oficialmente `v4` y mover anteriores a `archive/` cuando el usuario lo autorice |
| Todos los `Base_Data_SVR_VV_GA_ready*` | Archivo completo | Hay cuatro versiones similares del motor BaseData | Riesgo de importar versión incorrecta | Consolidar una única versión final |
| `AG_SVR_VoltVar_Binary_v4.py` | `fitness()` | Imprime `bits`, `real_chrom` y `val_fitness` en cada evaluación | Salida excesiva en corridas grandes | Cambiar a logging controlado por `verbose` |
| `AG_SVR_VoltVar_Binary_v4.py` | `_one_point_crossover()` | Crossover puede partir dentro de un gen de 3 bits | Puede producir saltos bruscos de genes; no necesariamente error | Evaluar crossover alineado a genes si se desea mayor interpretabilidad |
| `AG_SVR_VoltVar_Binary_v4.py` | `fitness()` | `n_sev` se calcula pero no se usa | Código muerto o métrica desaprovechada | Decidir si severidad bus-hours debe entrar al fitness |
| `AG_SVR_VoltVar_Binary_v4.py` | `__main__` | Parámetros hardcoded: población 10, generaciones 10, semilla 2025, límites 0.96-1.03 | Baja reproducibilidad si se cambian manualmente | Mover a archivo config o argumentos CLI |
| `Base_Data_SVR_VV_GA_ready_v4_export.py` | `build_voltvar_curve_6pts()` | `y` se calcula simétrico y luego se sobrescribe como `[0,0,0,0,-Q,-Q]` | Inconsistencia entre docstring y comportamiento; no hay inyección Q en baja tensión | Confirmar si es decisión metodológica o bug |
| `Base_Data_SVR_VV_GA_ready_v4_export.py` | `inserir_invcontrol_voltvar_todos_pvs()` | `derlist`, `DeltaQ_Factor`, tolerancias están construidos pero comentados | OpenDSS puede aplicar InvControl de forma no explícita o diferente a lo esperado | Confirmar asociación de PVSystems y estabilidad |
| `Base_Data_SVR_VV_GA_ready_v4_export.py` | `executar_cromossomo_svr_invcontrol()` | Retorna `FluxoReverso_max_kW` como `max(self.PerfilReverseFlow)`, distinto de `evaluate_chromosome()` | Métrica inconsistente si se usa este método auxiliar | Unificar definición de flujo reverso |
| `Base_Data_SVR_VV_GA_ready_v4_export.py` | `_get_plotter()` | Importa `BaseDataPlotter_SVR`, no encontrado en este proyecto | Plots delegados fallarán si el archivo no está en PYTHONPATH | Agregar archivo o documentar dependencia |
| `Base_Data_SVR_VV_GA_ready_v4_export.py` | `run_pyconsensus_T2()` | Importa `PyConsensus` externo no incluido | Engine `pyconsensus` puede fallar | Documentar instalación/ruta de PyConsensus |
| `Base_Data_SVR_VV_GA_ready_v4_export.py` | Comentarios iniciales | Docstring dice “current stage: SVR + file generation + PyConsensus KPIs”, pero el código ya incluye `InvControl` | Comentario obsoleto | Actualizar cuando se refactorice documentación interna |
| Proyecto | OLTC | No existe modelado explícito de OLTC | El artículo puede prometer OLTC pero el código solo controla `RegControl` genérico | Confirmar representación del OLTC en OpenDSS |
| Proyecto | Resultados GA | Historial de fitness se grafica pero no se exporta a CSV | Reproducibilidad limitada | Exportar historial por generación |

## 11. Suggested improvement roadmap

### Phase 1: Cleaning and organization

- Identificar oficialmente la versión final.
- Separar versiones antiguas en carpeta `archive/`.
- Unificar nombres de archivos.
- Crear README técnico.
- Añadir `.gitignore` para `.venv/`, resultados pesados y caches.

### Phase 2: Reproducibility

- Centralizar parámetros.
- Guardar configuración de cada corrida.
- Guardar semilla aleatoria.
- Guardar cromosoma final.
- Guardar fitness por generación.
- Guardar versión de Python y dependencias.

### Phase 3: Fitness improvement

- Revisar función fitness.
- Incorporar penalización por barras fuera de límites.
- Evaluar si incluir pérdidas, flujo reverso y cargamento del transformador.
- Normalizar indicadores.
- Decidir si usar severidad bus-hours además de barras únicas.

### Phase 4: Code refactoring

- Separar GA, OpenDSS runner, fitness, plotting y exportación.
- Evitar recompilaciones innecesarias si es posible.
- Mejorar nombres de clases y funciones.
- Separar OLTC y SVR si son dispositivos distintos en el experimento.
- Reemplazar prints por logging.

### Phase 5: Paper-ready results

- Exportar tablas.
- Exportar figuras en alta calidad.
- Generar resumen del mejor cromosoma.
- Comparar baseline vs optimized.
- Guardar curva Volt-Var optimizada.
- Guardar cambios de Vref por grupo regulador.
- Ejecutar múltiples semillas para análisis estadístico.

## 12. Questions before modifying the code

- ¿Cuál archivo debe considerarse oficialmente la versión final: `AG_SVR_VoltVar_Binary_v4.py` y `Base_Data_SVR_VV_GA_ready_v4_export.py`?
- ¿El fitness final debe minimizar solo Q de los inversores o también pérdidas, flujo reverso y cargamento?
- ¿Los límites de tensión serán fijos o variables por caso de estudio?
- ¿El OLTC y SVR deben tener el mismo rango de pasos?
- ¿El OLTC debe ser un gen separado del cromosoma?
- ¿La banda muerta Volt-Var será fija?
- ¿El factor de potencia mínimo será 0.9?
- ¿La curva Volt-Var debe inyectar Q en baja tensión o solo absorber Q en sobretensión?
- ¿Se debe usar `derlist` explícito en `InvControl`?
- ¿Se usará solo un alimentador o varios?
- ¿Se comparará siempre contra baseline?
- ¿Cuántas ejecuciones por semilla se usarán para resultados estadísticos?
- ¿Se usará `engine="invcontrol"` como flujo principal y `pyconsensus` solo como alternativa?
- ¿Qué archivos DSS y escenarios PV deben considerarse oficiales para los resultados del paper?
