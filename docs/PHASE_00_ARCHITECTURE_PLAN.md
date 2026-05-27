# PHASE_00_ARCHITECTURE_PLAN

## 1. Objetivo de la reestructuracion

Este documento define la arquitectura modular propuesta para el proyecto de algoritmo genetico orientado al control coordinado de OLTC, SVR(s) y curvas Volt-Var por zonas en redes de distribucion con alta penetracion fotovoltaica.

En esta nueva arquitectura, el algoritmo no insertara PVs ni DERs por porcentaje de penetracion. El caso de estudio recibira dos archivos OpenDSS:

- Un archivo DSS base de la red, sin el escenario DER/PV optimizado.
- Un archivo DSS con PVs/DERs ya insertados por el usuario o por otra herramienta externa.

El nuevo AG optimizara:

- Step o referencia del OLTC.
- Step o referencia de un SVR o varios SVRs.
- Parametros de curvas Volt-Var por zonas de la red.

El cromosoma futuro tendra la estructura conceptual:

```text
[OLTC | SVR_1 | ... | SVR_n | Zone_1: V3,V4,Q4 | ... | Zone_z: V3,V4,Q4]
```

Donde:

- `V3`: fin de la banda muerta de la curva Volt-Var.
- `V4`: punto de maxima absorcion reactiva.
- `Q4`: magnitud maxima de absorcion reactiva.

La segmentacion inicial de la red usara los SVRs como criterio topologico. Cada zona podra tener una curva Volt-Var diferente.

## 2. Principios de arquitectura

- Separar lectura de casos, extraccion de red, segmentacion, controles, simulacion, optimizacion, visualizacion y exportacion.
- Evitar que el AG conozca detalles internos de OpenDSS; el AG debe evaluar cromosomas mediante una interfaz de simulacion.
- Representar OLTC, SVR, PV/DER, zonas y curvas Volt-Var con modelos explicitos.
- Mantener las versiones antiguas en su ubicacion actual hasta que exista una version modular validada.
- Crear salidas reproducibles: configuracion usada, baseline, resultados optimizados, KPIs, graficos y reportes.
- Priorizar funciones pequenas, testeables y con entradas/salidas claras.

## 3. Estructura de carpetas propuesta

```text
AG_SVR_VV/
  config/
    default_config.yaml
    case_schema.yaml
    ga_config.yaml
    visualization_config.yaml

  network/
    __init__.py
    case_loader.py
    dss_interface.py
    network_model.py
    network_extractor.py
    device_mapper.py

  segmentation/
    __init__.py
    zone_model.py
    svr_based_segmentation.py
    zone_assignment.py

  controls/
    __init__.py
    oltc_model.py
    svr_model.py
    volt_var_curve.py
    control_candidate.py
    control_applier.py

  optimization/
    __init__.py
    chromosome_layout.py
    chromosome_decoder.py
    constraints.py
    evaluator.py
    fitness.py
    genetic_algorithm.py
    population.py

  simulation/
    __init__.py
    simulation_runner.py
    baseline_runner.py
    optimized_runner.py
    kpi_calculator.py
    timeseries.py

  visualization/
    __init__.py
    network_topology_plot.py
    pv_plot.py
    regulator_plot.py
    zone_plot.py
    baseline_kpi_plot.py
    optimized_kpi_plot.py
    comparison_plot.py
    ga_evolution_plot.py
    volt_var_curve_plot.py
    dashboard.py

  results/
    __init__.py
    result_models.py
    result_store.py
    report_builder.py
    exporters.py

  utils/
    __init__.py
    logging_utils.py
    path_utils.py
    validation.py
    serialization.py
    constants.py

  docs/
    PHASE_00_ARCHITECTURE_PLAN.md
    PHASE_01_PROJECT_SCAFFOLDING.md
    ...

  outputs/
    cases/
    runs/
    figures/
    reports/
    tables/

  archive/
    legacy_versions/
    experiments/
```

Nota: esta estructura es una propuesta objetivo. En esta fase no se deben mover, renombrar ni modificar los archivos Python existentes.

## 4. Modulos propuestos

### 4.1 `config`

Responsabilidad:

- Centralizar parametros del caso, rutas, limites de controles, parametros del AG, configuracion de visualizacion y opciones de simulacion.
- Evitar constantes dispersas dentro del codigo.

Archivos sugeridos:

- `default_config.yaml`: configuracion general del proyecto.
- `case_schema.yaml`: estructura esperada para definir un caso de estudio.
- `ga_config.yaml`: tamano de poblacion, generaciones, cruza, mutacion, elitismo y semillas.
- `visualization_config.yaml`: estilos, formatos, DPI, paletas y opciones de graficos.

Clases o funciones principales:

- `load_config(path)`.
- `validate_config(config, schema)`.
- `merge_config(default_config, user_config)`.

Entradas:

- Archivos YAML/JSON de configuracion.
- Rutas a archivos DSS base y DSS con DER/PV.

Salidas:

- Objeto de configuracion validado.
- Parametros listos para los modulos `network`, `simulation`, `optimization` y `visualization`.

Relacion con otros modulos:

- Es leido por casi todos los modulos.
- No debe depender de OpenDSS ni del AG.

### 4.2 `network`

Responsabilidad:

- Cargar casos OpenDSS.
- Conectar con el motor OpenDSS.
- Extraer buses, lineas, transformadores, reguladores, cargas, PVs/DERs y mediciones relevantes.
- Construir una representacion interna de la red.

Archivos sugeridos:

- `case_loader.py`: carga y validacion de rutas del caso.
- `dss_interface.py`: wrapper para comandos y consultas OpenDSS.
- `network_model.py`: modelos de datos para buses, ramas, fases y dispositivos.
- `network_extractor.py`: extraccion de topologia y atributos electricos.
- `device_mapper.py`: identificacion y mapeo de OLTC, SVRs, PVs/DERs y zonas candidatas.

Clases o funciones principales:

- `CaseDefinition`.
- `DSSInterface`.
- `NetworkModel`.
- `Bus`, `Branch`, `Transformer`, `Regulator`, `PVSystem`.
- `load_case(base_dss_path, der_dss_path)`.
- `extract_network(dss_interface)`.
- `map_devices(network_model, dss_interface)`.

Entradas:

- Archivo DSS base.
- Archivo DSS con PVs/DERs ya insertados.
- Configuracion del caso.

Salidas:

- Modelo interno de red.
- Inventario de dispositivos.
- Mapeo de PVs/DERs a buses.
- Mapeo preliminar de OLTC/SVR.

Relacion con otros modulos:

- Alimenta `segmentation`, `controls`, `simulation` y `visualization`.
- Usa `config` y `utils`.

### 4.3 `segmentation`

Responsabilidad:

- Dividir la red en zonas electricas/topologicas.
- Usar inicialmente los SVRs como criterio de segmentacion.
- Asignar buses, cargas y PVs/DERs a zonas.

Archivos sugeridos:

- `zone_model.py`: definicion de zona.
- `svr_based_segmentation.py`: algoritmo inicial de segmentacion por SVR.
- `zone_assignment.py`: asignacion de elementos de red a zonas.

Clases o funciones principales:

- `NetworkZone`.
- `segment_by_svr(network_model, regulator_map)`.
- `assign_buses_to_zones(network_model, svr_locations)`.
- `assign_pvs_to_zones(pv_map, zones)`.
- `validate_zones(zones, network_model)`.

Entradas:

- Modelo interno de red.
- Ubicacion topologica de SVRs.
- Lista de buses, ramas y PVs/DERs.

Salidas:

- Lista de zonas.
- Mapeo `bus -> zone`.
- Mapeo `pv/der -> zone`.
- Relacion `zone -> controlling_svr` cuando aplique.

Relacion con otros modulos:

- Recibe datos de `network`.
- Entrega zonas a `controls`, `optimization`, `simulation` y `visualization`.

### 4.4 `controls`

Responsabilidad:

- Modelar controles optimizables: OLTC, SVRs y curvas Volt-Var por zona.
- Convertir decisiones del cromosoma en comandos aplicables a OpenDSS.
- Validar limites electricos y operativos de cada control.

Archivos sugeridos:

- `oltc_model.py`: modelo del OLTC.
- `svr_model.py`: modelo de SVR.
- `volt_var_curve.py`: modelo de curva Volt-Var.
- `control_candidate.py`: solucion candidata decodificada.
- `control_applier.py`: aplicacion de controles al caso OpenDSS.

Clases o funciones principales:

- `OLTCControl`.
- `SVRControl`.
- `VoltVarCurve`.
- `ZoneVoltVarControl`.
- `ControlCandidate`.
- `build_volt_var_curve(v3, v4, q4)`.
- `apply_control_candidate(dss_interface, candidate)`.
- `validate_control_candidate(candidate, constraints)`.

Entradas:

- Cromosoma decodificado.
- Mapeo de OLTC/SVR.
- Zonas de red.
- Limites de taps, referencias y parametros Volt-Var.

Salidas:

- Candidato de control validado.
- Comandos OpenDSS o llamadas de API para aplicar OLTC, SVRs y curvas Volt-Var.

Relacion con otros modulos:

- Recibe estructura desde `optimization`.
- Usa dispositivos de `network` y zonas de `segmentation`.
- Es usado por `simulation` para evaluar candidatos.

### 4.5 `optimization`

Responsabilidad:

- Definir el cromosoma.
- Decodificar genes a controles fisicos.
- Evaluar candidatos mediante simulacion.
- Implementar restricciones, funcion objetivo y algoritmo genetico.

Archivos sugeridos:

- `chromosome_layout.py`: definicion dinamica del cromosoma.
- `chromosome_decoder.py`: conversion genotipo -> fenotipo.
- `constraints.py`: limites y reglas de factibilidad.
- `evaluator.py`: evaluacion de cromosomas.
- `fitness.py`: funcion de aptitud.
- `genetic_algorithm.py`: ciclo principal del AG.
- `population.py`: inicializacion, seleccion, cruza y mutacion.

Clases o funciones principales:

- `ChromosomeLayout`.
- `GeneSpec`.
- `ChromosomeDecoder`.
- `ChromosomeEvaluator`.
- `FitnessFunction`.
- `GeneticAlgorithm`.
- `create_layout(oltc, svrs, zones)`.
- `decode_chromosome(chromosome, layout)`.
- `evaluate_chromosome(chromosome, simulation_runner)`.

Entradas:

- Inventario de OLTC/SVR.
- Zonas de red.
- Parametros de AG.
- Limites de controles.
- Resultados de simulacion por candidato.

Salidas:

- Mejor cromosoma.
- Mejor candidato de control.
- Historial de fitness.
- Historial de restricciones y KPIs.

Relacion con otros modulos:

- Depende de `controls` para decodificar/aplicar decisiones.
- Depende de `simulation` para evaluar candidatos.
- Entrega resultados a `results` y `visualization`.

### 4.6 `simulation`

Responsabilidad:

- Ejecutar simulaciones OpenDSS para baseline y candidatos optimizados.
- Calcular KPIs electricos.
- Mantener separada la evaluacion electrica de la logica del AG.

Archivos sugeridos:

- `simulation_runner.py`: interfaz comun para ejecutar simulaciones.
- `baseline_runner.py`: simulacion del caso base y del caso DER/PV sin optimizacion.
- `optimized_runner.py`: simulacion de candidatos del AG.
- `kpi_calculator.py`: calculo de KPIs.
- `timeseries.py`: soporte para perfiles temporales si el caso lo requiere.

Clases o funciones principales:

- `SimulationRunner`.
- `BaselineRunner`.
- `OptimizedRunner`.
- `SimulationResult`.
- `KPICalculator`.
- `run_baseline(case_definition)`.
- `run_candidate(control_candidate)`.
- `calculate_kpis(simulation_result)`.

Entradas:

- Caso OpenDSS cargado.
- Candidato de control.
- Configuracion de simulacion.
- Zonas de red.

Salidas:

- Tensiones por bus/fase.
- Potencias, perdidas, taps, estados de reguladores.
- KPIs por red completa y por zona.
- Indicadores de violaciones tecnicas.

Relacion con otros modulos:

- Usa `network` y `controls`.
- Alimenta `optimization`, `results` y `visualization`.

### 4.7 `visualization`

Responsabilidad:

- Generar graficos para inspeccion del caso, baseline, optimizacion y resultados finales.
- Visualizar topologia, PVs, OLTC/SVR, zonas, KPIs, comparaciones, evolucion del AG y curvas Volt-Var por zona.

Archivos sugeridos:

- `network_topology_plot.py`: topologia de la red.
- `pv_plot.py`: ubicacion y capacidad de PVs/DERs.
- `regulator_plot.py`: OLTC/SVR sobre la red.
- `zone_plot.py`: zonas de red.
- `baseline_kpi_plot.py`: KPIs baseline.
- `optimized_kpi_plot.py`: KPIs optimizados.
- `comparison_plot.py`: comparacion baseline vs optimizado.
- `ga_evolution_plot.py`: evolucion del AG.
- `volt_var_curve_plot.py`: curvas Volt-Var por zona.
- `dashboard.py`: composicion de vistas principales.

Clases o funciones principales:

- `plot_network_topology(network_model)`.
- `plot_pvs(network_model, pv_map)`.
- `plot_regulators(network_model, regulator_map)`.
- `plot_zones(network_model, zones)`.
- `plot_baseline_kpis(kpis)`.
- `plot_optimized_kpis(kpis)`.
- `plot_baseline_vs_optimized(baseline, optimized)`.
- `plot_ga_evolution(ga_history)`.
- `plot_zone_volt_var_curves(zone_controls)`.

Entradas:

- Modelo de red.
- Mapeos de dispositivos.
- Zonas.
- KPIs baseline y optimizados.
- Historial del AG.
- Curvas Volt-Var por zona.

Salidas:

- Figuras PNG/SVG/PDF.
- Tablas visuales.
- Dashboard o reporte visual.

Relacion con otros modulos:

- Consume datos de `network`, `segmentation`, `simulation`, `optimization` y `results`.
- No debe modificar simulaciones ni candidatos.

### 4.8 `results`

Responsabilidad:

- Persistir resultados de corridas.
- Exportar KPIs, cromosomas, configuraciones, graficos y reportes.
- Mantener trazabilidad entre caso, configuracion, baseline y solucion optimizada.

Archivos sugeridos:

- `result_models.py`: modelos de salida.
- `result_store.py`: gestion de carpetas y nombres de corrida.
- `report_builder.py`: generacion de reportes.
- `exporters.py`: exportacion CSV, JSON, Excel o Markdown.

Clases o funciones principales:

- `RunResult`.
- `BaselineResult`.
- `OptimizationResult`.
- `ResultStore`.
- `create_run_directory(config)`.
- `save_json(data, path)`.
- `save_kpi_table(kpis, path)`.
- `build_markdown_report(run_result)`.

Entradas:

- Configuracion validada.
- Resultados baseline.
- Resultado optimizado.
- Historial del AG.
- Figuras generadas.

Salidas:

- Directorios bajo `outputs/runs/`.
- Archivos JSON/CSV/Excel/Markdown.
- Reportes tecnicos.

Relacion con otros modulos:

- Recibe datos de `simulation`, `optimization` y `visualization`.
- Usa `utils` para serializacion, rutas y logging.

### 4.9 `utils`

Responsabilidad:

- Proveer utilidades transversales sin logica de dominio pesada.
- Centralizar validaciones comunes, logging, rutas, constantes y serializacion.

Archivos sugeridos:

- `logging_utils.py`.
- `path_utils.py`.
- `validation.py`.
- `serialization.py`.
- `constants.py`.

Clases o funciones principales:

- `get_logger(name)`.
- `ensure_directory(path)`.
- `resolve_project_path(relative_path)`.
- `validate_file_exists(path)`.
- `to_json_serializable(obj)`.

Entradas:

- Rutas.
- Objetos de datos.
- Configuraciones.

Salidas:

- Logs.
- Directorios creados.
- Objetos serializables.
- Errores de validacion claros.

Relacion con otros modulos:

- Puede ser usado por cualquier modulo.
- No debe depender de modulos de dominio para evitar dependencias circulares.

### 4.10 `docs`

Responsabilidad:

- Documentar arquitectura, fases, decisiones tecnicas, convenciones y validaciones.

Archivos sugeridos:

- `PHASE_00_ARCHITECTURE_PLAN.md`.
- Un documento por fase de implementacion.
- Guias de uso y validacion.

Entradas:

- Decisiones de diseno.
- Resultados de implementacion.
- Supuestos del proyecto.

Salidas:

- Documentacion tecnica versionable.

Relacion con otros modulos:

- Guia la implementacion.
- No participa en ejecucion del codigo.

### 4.11 `outputs`

Responsabilidad:

- Almacenar salidas generadas por corridas, graficos, tablas y reportes.
- Separar resultados reproducibles del codigo fuente.

Subcarpetas sugeridas:

- `outputs/cases/`.
- `outputs/runs/`.
- `outputs/figures/`.
- `outputs/reports/`.
- `outputs/tables/`.

Entradas:

- Resultados de simulacion.
- Resultados de optimizacion.
- Figuras y reportes.

Salidas:

- Artefactos de ejecucion.

Relacion con otros modulos:

- Es escrito principalmente por `results` y `visualization`.

### 4.12 `archive`

Responsabilidad:

- Guardar versiones antiguas, experimentos o scripts heredados cuando se decida moverlos en una fase posterior.
- Mantener separada la historia experimental del codigo modular final.

Subcarpetas sugeridas:

- `archive/legacy_versions/`.
- `archive/experiments/`.

Entradas:

- Scripts antiguos.
- Notebooks o experimentos obsoletos.

Salidas:

- Referencia historica organizada.

Relacion con otros modulos:

- No debe ser importado por el codigo modular.
- No debe modificarse en esta fase.

## 5. Flujo de datos propuesto

```text
config
  -> network.case_loader
  -> network.dss_interface
  -> network.network_extractor
  -> network.device_mapper
  -> segmentation.svr_based_segmentation
  -> controls model definitions
  -> optimization.chromosome_layout
  -> simulation.baseline_runner
  -> optimization.genetic_algorithm
      -> chromosome_decoder
      -> control_applier
      -> simulation_runner
      -> kpi_calculator
      -> fitness
  -> results.result_store
  -> visualization plots
  -> report_builder
```

## 6. Modelo conceptual del caso de estudio

El caso de estudio debe contener como minimo:

```yaml
case:
  name: "case_name"
  base_dss_path: "path/to/base.dss"
  der_dss_path: "path/to/with_der.dss"
  mode: "snapshot"
  frequency_hz: 60

controls:
  oltc:
    enabled: true
    name: null
  svrs:
    enabled: true
    names: []
  volt_var:
    enabled: true
    zones_mode: "svr_based"

optimization:
  population_size: 80
  generations: 100
  seed: 123

outputs:
  run_root: "outputs/runs"
```

## 7. Cromosoma futuro

Estructura:

```text
[OLTC | SVR_1 | ... | SVR_n | Zone_1: V3,V4,Q4 | ... | Zone_z: V3,V4,Q4]
```

Interpretacion:

- `OLTC`: gen discreto o continuo segun se optimice step o referencia.
- `SVR_i`: gen discreto o continuo por cada SVR detectado o configurado.
- `Zone_j.V3`: tension donde termina la banda muerta.
- `Zone_j.V4`: tension donde se alcanza la maxima absorcion reactiva.
- `Zone_j.Q4`: magnitud maxima de absorcion reactiva.

Reglas iniciales sugeridas:

- `V4 > V3`.
- `V3` y `V4` deben estar dentro de limites configurables.
- `Q4` debe ser no negativo si se modela como magnitud de absorcion.
- Cada zona debe tener exactamente una curva Volt-Var activa.
- Las curvas deben poder serializarse y graficarse.

## 8. KPIs iniciales sugeridos

KPIs tecnicos:

- Numero de violaciones de tension.
- Magnitud maxima de sobretension.
- Magnitud maxima de subtension.
- Energia o suma ponderada de desviaciones de tension.
- Perdidas activas totales.
- Perdidas reactivas totales.
- Potencia reactiva absorbida por PVs/DERs.
- Numero de cambios de tap o distancia respecto al estado base.
- KPIs por zona y globales.

KPIs comparativos:

- Baseline sin optimizacion vs optimizado.
- Red completa vs zonas.
- Antes/despues por bus critico.
- Antes/despues por fase si la informacion esta disponible.

## 9. Visualizaciones requeridas

La arquitectura debe soportar al menos:

- Topologia de la red.
- Ubicacion y capacidad de PVs/DERs.
- Ubicacion de OLTC/SVR.
- Zonas de red.
- KPIs baseline.
- KPIs optimizados.
- Comparacion baseline vs optimizado.
- Evolucion del AG por generacion.
- Curvas Volt-Var por zona.

## 10. Plan de implementacion por fases

### PHASE_01_PROJECT_SCAFFOLDING

Objetivo:

- Crear estructura de carpetas modular sin migrar todavia la logica antigua.

Entregables:

- Carpetas base.
- Archivos `__init__.py`.
- Configuraciones iniciales.
- Documento de convenciones.

Criterio de salida:

- El proyecto importa paquetes vacios sin errores.

### PHASE_02_CASE_LOADER

Objetivo:

- Implementar carga de configuracion y validacion de rutas a DSS base y DSS con DER/PV.

Entregables:

- `config/default_config.yaml`.
- `network/case_loader.py`.
- Validaciones de existencia y extension.

Criterio de salida:

- Un caso puede cargarse sin ejecutar optimizacion.

### PHASE_03_NETWORK_EXTRACTION

Objetivo:

- Extraer topologia y elementos electricos desde OpenDSS.

Entregables:

- `network/dss_interface.py`.
- `network/network_model.py`.
- `network/network_extractor.py`.

Criterio de salida:

- Se obtiene un modelo interno con buses, ramas y elementos principales.

### PHASE_04_DEVICE_MAPPING

Objetivo:

- Identificar OLTC, SVR(s), PVs/DERs y su ubicacion en la red.

Entregables:

- `network/device_mapper.py`.
- Inventarios estructurados de dispositivos.

Criterio de salida:

- Los dispositivos controlables y DER/PV quedan mapeados a buses o ramas.

### PHASE_05_NETWORK_SEGMENTATION

Objetivo:

- Segmentar la red usando inicialmente los SVRs como criterio topologico.

Entregables:

- `segmentation/zone_model.py`.
- `segmentation/svr_based_segmentation.py`.
- `segmentation/zone_assignment.py`.

Criterio de salida:

- Cada bus y cada PV/DER relevante queda asignado a una zona.

### PHASE_06_INITIAL_VISUALIZATION

Objetivo:

- Crear visualizaciones de inspeccion del caso antes de optimizar.

Entregables:

- Grafico de topologia.
- Grafico de PVs/DERs.
- Grafico de OLTC/SVR.
- Grafico de zonas.

Criterio de salida:

- Se generan figuras reproducibles en `outputs/figures/`.

### PHASE_07_CONTROL_MODELS

Objetivo:

- Modelar OLTC, SVRs y curvas Volt-Var por zona.

Entregables:

- `controls/oltc_model.py`.
- `controls/svr_model.py`.
- `controls/volt_var_curve.py`.
- `controls/control_candidate.py`.

Criterio de salida:

- Un candidato de control puede representarse y validarse sin correr el AG.

### PHASE_08_CHROMOSOME_LAYOUT

Objetivo:

- Construir dinamicamente el cromosoma segun numero de SVRs y zonas.

Entregables:

- `optimization/chromosome_layout.py`.
- `optimization/chromosome_decoder.py`.

Criterio de salida:

- El layout produce la estructura `[OLTC | SVRs | zonas]` y permite decodificacion.

### PHASE_09_CHROMOSOME_EVALUATOR

Objetivo:

- Conectar cromosoma, candidato de control, simulacion y KPIs.

Entregables:

- `optimization/evaluator.py`.
- `controls/control_applier.py`.
- `simulation/simulation_runner.py`.

Criterio de salida:

- Un cromosoma individual puede evaluarse y retornar KPIs.

### PHASE_10_BASELINE_AND_KPIS

Objetivo:

- Ejecutar baseline y definir KPIs oficiales del proyecto.

Entregables:

- `simulation/baseline_runner.py`.
- `simulation/kpi_calculator.py`.
- Exportacion de KPIs baseline.

Criterio de salida:

- Existe una referencia baseline reproducible para comparar la optimizacion.

### PHASE_11_FITNESS_FUNCTION

Objetivo:

- Definir funcion objetivo y penalizaciones.

Entregables:

- `optimization/fitness.py`.
- `optimization/constraints.py`.

Criterio de salida:

- Los KPIs se convierten en fitness escalar con penalizaciones explicitas.

### PHASE_12_GENETIC_ALGORITHM

Objetivo:

- Implementar el ciclo completo del algoritmo genetico.

Entregables:

- `optimization/population.py`.
- `optimization/genetic_algorithm.py`.
- Historial por generacion.

Criterio de salida:

- El AG produce una mejor solucion y un historial de convergencia.

### PHASE_13_RESULTS_VISUALIZATION

Objetivo:

- Visualizar resultados optimizados y comparaciones.

Entregables:

- `visualization/baseline_kpi_plot.py`.
- `visualization/optimized_kpi_plot.py`.
- `visualization/comparison_plot.py`.
- `visualization/ga_evolution_plot.py`.
- `visualization/volt_var_curve_plot.py`.

Criterio de salida:

- Se generan graficos de baseline, optimizado, comparacion, evolucion del AG y curvas por zona.

### PHASE_14_RESULTS_EXPORT_AND_REPORT

Objetivo:

- Exportar resultados finales y reporte tecnico.

Entregables:

- `results/result_models.py`.
- `results/result_store.py`.
- `results/exporters.py`.
- `results/report_builder.py`.

Criterio de salida:

- Cada corrida genera carpeta con configuracion, KPIs, solucion, figuras y reporte.

### PHASE_15_FINAL_INTEGRATION

Objetivo:

- Integrar flujo completo desde configuracion hasta reporte final.

Entregables:

- Script o CLI principal.
- Pruebas de integracion.
- Documentacion de uso.

Criterio de salida:

- Una corrida completa puede ejecutarse de punta a punta con un caso DSS base y un caso DSS con DER/PV.

## 11. Checklist de decisiones pendientes

Antes de iniciar la implementacion, confirmar:

- [ ] Motor OpenDSS a utilizar: `OpenDSSDirect.py`, `py-dss-interface`, COM de OpenDSS u otra interfaz.
- [ ] Formato de configuracion preferido: YAML, JSON o Python.
- [ ] Si `OLTC` y `SVR` se optimizaran por step discreto, referencia continua o ambos modos.
- [ ] Limites permitidos para taps/referencias de OLTC y SVRs.
- [ ] Rangos permitidos para `V3`, `V4` y `Q4`.
- [ ] Convencion de signo de `Q4`: magnitud positiva de absorcion o valor negativo de potencia reactiva.
- [ ] Definicion exacta de curva Volt-Var completa: puntos `V1`, `V2`, `V3`, `V4` y tratamiento de `Q1/Q2/Q3/Q4`.
- [ ] Si habra una curva por zona, por PV dentro de zona o por grupo de inversores.
- [ ] Criterio inicial para detectar el OLTC automaticamente.
- [ ] Criterio inicial para detectar SVRs automaticamente.
- [ ] Como tratar redes con cero SVRs.
- [ ] Como tratar redes con SVRs en paralelo o topologias malladas.
- [ ] Si la simulacion sera snapshot, diaria, anual o por perfiles temporales.
- [ ] KPIs obligatorios y pesos de la funcion fitness.
- [ ] Penalizaciones por violacion de tension, uso de reactivos, perdidas y movimientos de tap.
- [ ] Formato requerido para reportes finales: Markdown, HTML, PDF, Excel o combinacion.
- [ ] Convencion de nombres para corridas en `outputs/runs/`.
- [ ] Si las versiones antiguas se moveran a `archive/legacy_versions/` en una fase posterior o permaneceran en raiz.
