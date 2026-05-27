# PHASE_01_PROJECT_SCAFFOLDING

## Objetivo

Crear la estructura base del nuevo proyecto modular para el algoritmo genetico de control coordinado OLTC/SVR/Volt-Var, sin migrar codigo antiguo, sin ejecutar OpenDSS y sin implementar todavia logica de optimizacion, segmentacion, simulacion o modelos de control.

## Carpetas creadas o verificadas

- `config/`
- `network/`
- `segmentation/`
- `controls/`
- `optimization/`
- `simulation/`
- `visualization/`
- `results/`
- `utils/`
- `docs/`
- `outputs/`
- `outputs/runs/`
- `outputs/figures/`
- `outputs/reports/`
- `outputs/tables/`
- `archive/`
- `archive/legacy_versions/`
- `archive/experiments/`

## Archivos de configuracion creados

- `config/default_config.yaml`: estructura inicial del caso, interfaz OpenDSS, limites de tension, controles, segmentacion y salidas.
- `config/ga_config.yaml`: parametros iniciales del algoritmo genetico.
- `config/fitness_config.yaml`: activacion de terminos de fitness y pesos iniciales.
- `config/visualization_config.yaml`: opciones iniciales para figuras y visualizaciones.

## Modulos Python inicializados

Se crearon archivos `__init__.py` para los paquetes:

- `network`
- `segmentation`
- `controls`
- `optimization`
- `simulation`
- `visualization`
- `results`
- `utils`

Tambien se crearon archivos Python minimos con docstrings y placeholders:

- `network/case_loader.py`
- `network/dss_interface.py`
- `network/network_model.py`
- `network/network_extractor.py`
- `network/device_mapper.py`
- `segmentation/zone_model.py`
- `segmentation/svr_based_segmentation.py`
- `segmentation/zone_assignment.py`
- `controls/oltc_model.py`
- `controls/svr_model.py`
- `controls/volt_var_curve.py`
- `controls/control_candidate.py`
- `controls/control_applier.py`
- `optimization/chromosome_layout.py`
- `optimization/chromosome_decoder.py`
- `optimization/constraints.py`
- `optimization/evaluator.py`
- `optimization/fitness.py`
- `optimization/genetic_algorithm.py`
- `optimization/population.py`
- `simulation/simulation_runner.py`
- `simulation/baseline_runner.py`
- `simulation/optimized_runner.py`
- `simulation/kpi_calculator.py`
- `simulation/timeseries.py`
- `visualization/network_topology_plot.py`
- `visualization/pv_plot.py`
- `visualization/regulator_plot.py`
- `visualization/zone_plot.py`
- `visualization/baseline_kpi_plot.py`
- `visualization/optimized_kpi_plot.py`
- `visualization/comparison_plot.py`
- `visualization/ga_evolution_plot.py`
- `visualization/volt_var_curve_plot.py`
- `visualization/dashboard.py`
- `results/result_models.py`
- `results/result_store.py`
- `results/report_builder.py`
- `results/exporters.py`
- `utils/logging_utils.py`
- `utils/path_utils.py`
- `utils/validation.py`
- `utils/serialization.py`
- `utils/constants.py`

## Responsabilidad prevista por modulo

- `config`: centralizar parametros del caso, AG, fitness, visualizacion y salidas.
- `network`: cargar definiciones de caso, encapsular acceso futuro a OpenDSS y extraer la red.
- `segmentation`: definir zonas y asignar buses/PVs/DERs a zonas.
- `controls`: representar OLTC, SVRs, curvas Volt-Var y candidatos de control.
- `optimization`: definir cromosoma, restricciones, evaluacion, fitness y ciclo del AG.
- `simulation`: coordinar simulaciones baseline y optimizadas, y calcular KPIs.
- `visualization`: generar graficos de red, dispositivos, zonas, KPIs, evolucion del AG y curvas Volt-Var.
- `results`: persistir resultados, exportar tablas y construir reportes.
- `utils`: proveer utilidades transversales de logging, rutas, validacion, serializacion y constantes.
- `outputs`: almacenar artefactos generados por corridas.
- `archive`: reservar espacio para versiones antiguas y experimentos en fases posteriores.

## No implementado todavia

- No se implemento el nuevo algoritmo genetico.
- No se implemento segmentacion de red.
- No se implementaron modelos completos de OLTC, SVR ni Volt-Var.
- No se implemento extraccion de red desde OpenDSS.
- No se ejecuto OpenDSS.
- No se importo `py_dss_interface`.
- No se implementaron calculos de KPIs.
- No se implementaron graficos reales.
- No se implemento exportacion final de resultados.

## Archivos antiguos no tocados

Los scripts heredados permanecen en su ubicacion actual. En particular, esta fase no modifica:

- `AG_SVR_VoltVar_Binary.py`
- `AG_SVR_VoltVar_Binary_v2.py`
- `AG_SVR_VoltVar_Binary_v3.py`
- `AG_SVR_VoltVar_Binary_v4.py`
- `Base_Data_SVR_VV_GA_ready.py`
- `Base_Data_SVR_VV_GA_ready_v2.py`
- `Base_Data_SVR_VV_GA_ready_v3.py`
- `Base_Data_SVR_VV_GA_ready_v4_export.py`

## Verificacion del scaffolding

La verificacion minima recomendada para esta fase es:

```powershell
python -m compileall network segmentation controls optimization simulation visualization results utils
```

Esta validacion solo compila los modulos Python y no ejecuta simulaciones OpenDSS.

Tambien se puede verificar manualmente que existan:

- Carpetas base de arquitectura.
- Configuraciones YAML iniciales.
- Archivos `__init__.py`.
- Placeholders Python sin ejecucion automatica.

## Criterio de cierre

PHASE_01 se considera completa cuando:

- La estructura modular existe.
- Los paquetes Python compilan.
- Los archivos de configuracion iniciales existen.
- La documentacion de la fase esta creada.
- El log de implementacion esta actualizado.
- No se modificaron ni movieron archivos antiguos.
