# PHASE_02_CASE_LOADER

## Objetivo

Implementar la carga y validacion del caso de estudio desde archivos YAML, preparando rutas OpenDSS para una red base y, opcionalmente, un archivo DSS con PVs/DERs ya insertados.

Esta fase no ejecuta OpenDSS, no ejecuta `solve`, no corre simulaciones diarias y no implementa todavia el algoritmo genetico.

## Archivos implementados o actualizados

- `config/default_config.yaml`
- `network/case_loader.py`
- `network/dss_interface.py`
- `utils/path_utils.py`
- `utils/validation.py`
- `utils/serialization.py`
- `docs/PHASE_02_CASE_LOADER.md`
- `docs/IMPLEMENTATION_LOG.md`

## Estructura esperada del YAML

```yaml
case:
  name: "example_case"
  base_dss_path: null
  der_dss_path: null
  frequency_hz: 60
  simulation_mode: "daily"
  simulation_hours: 24

opendss:
  interface: "py_dss_interface"
  controlmode: "STATIC"
  compile_on_load: false
  redirect_der_file: true

voltage_limits:
  vmin: 0.96
  vmax: 1.03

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
    deadband_low: 1.00
    deadband_high_initial: 1.01
    pf_min: 0.90

segmentation:
  method: "svr_based"

outputs:
  run_root: "outputs/runs"
```

`base_dss_path` es obligatorio para cargar un caso real. `der_dss_path` puede ser `null`; si existe y `opendss.redirect_der_file` es `true`, se valida como archivo `.dss`.

## `CaseDefinition`

`CaseDefinition` es una dataclass inmutable que representa un caso ya interpretado desde YAML. Contiene:

- Nombre del caso.
- Ruta del DSS base.
- Ruta opcional del DSS con PVs/DERs.
- Frecuencia.
- Modo y duracion de simulacion configurados.
- Interfaz OpenDSS prevista.
- `controlmode`.
- Flags `compile_on_load` y `redirect_der_file`.
- Limites de tension.
- Carpeta raiz de salidas.

Incluye:

- `has_der_file`: indica si existe ruta DER/PV configurada.
- `to_dict()`: exporta la definicion con valores serializables.

## `CaseLoader`

`CaseLoader` carga y valida un YAML de configuracion.

Metodos principales:

- `load_config()`: lee YAML y valida claves superiores requeridas.
- `build_case_definition()`: construye `CaseDefinition`.
- `validate_case_files(case_definition)`: valida existencia y extension `.dss`.
- `load_case()`: ejecuta carga, construccion y validacion.
- `to_dict()`: exporta la definicion del caso validado.

Tambien existe la funcion de conveniencia:

```python
from network.case_loader import load_case_from_config

case = load_case_from_config("path/to/case_config.yaml")
```

## `DSSInterface`

`DSSInterface` es una clase minima para uso futuro. En esta fase solo construye comandos:

- `build_compile_command()`
- `build_redirect_command()`
- `get_startup_commands()`

Ejemplo de salida esperada:

```text
compile "path/to/base.dss"
redirect "path/to/der.dss"
```

El metodo opcional `initialize_engine()` importa `py_dss_interface` dentro del metodo y no se llama automaticamente.

## Validaciones implementadas

En `utils/validation.py`:

- `validate_file_exists(path, label="file")`
- `validate_dss_file(path, label="DSS file")`
- `validate_directory_exists(path, label="directory")`
- `validate_required_keys(data, required_keys, context="config")`

En `utils/path_utils.py`:

- `resolve_path(path_like, base_dir=None)`
- `ensure_directory(path_like)`
- `get_project_root()`
- `make_relative_if_possible(path, start=None)`

En `utils/serialization.py`:

- `load_yaml(path)`
- `save_yaml(data, path)`
- `save_json(data, path)`
- `load_json(path)`

Si PyYAML no esta disponible, `load_yaml()` y `save_yaml()` informan que se debe instalar `pyyaml`.

## No implementado todavia

- No se ejecuta OpenDSS.
- No se ejecuta `solve`.
- No se corre simulacion diaria.
- No se implementa extraccion de red.
- No se implementa segmentacion.
- No se implementan modelos OLTC/SVR/Volt-Var completos.
- No se implementa funcion fitness.
- No se implementa algoritmo genetico.
- No se generan resultados electricos.

## Como probar sin ejecutar OpenDSS

Con un YAML que apunte a archivos `.dss` existentes:

```python
from network.case_loader import CaseLoader
from network.dss_interface import DSSInterface

loader = CaseLoader("path/to/case_config.yaml")
case = loader.load_case()
print(case.to_dict())

dss = DSSInterface(case)
print(dss.get_startup_commands())
```

Para validar sintaxis de los modulos:

```powershell
python -m compileall network utils
```

Si `python` global no esta disponible, usar el Python del entorno virtual:

```powershell
.\.venv\Scripts\python.exe -m compileall network utils
```

## Nota sobre `config/default_config.yaml`

El archivo `config/default_config.yaml` conserva rutas `null` por defecto para no imponer rutas reales. Por eso `CaseLoader("config/default_config.yaml").load_case()` fallara hasta que `base_dss_path` apunte a un archivo DSS existente. Esto es esperado y evita una configuracion falsa.
