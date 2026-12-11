# AGENTS.md

Reglas para cualquier agente (o persona) que trabaje en este repositorio.

## Codigo

- Codigo limpio y eficiente. Nada de sobre ingenieria: si una funcion
  simple resuelve, no se agrega una abstraccion encima.
- `core/` usa solo la libreria estandar de Python (>= 3.11). Mantenlo asi:
  la deteccion no debe arrastrar dependencias.
- La UI (`app/zanaves.py`) depende de PyGObject, GTK4 y libadwaita. Nada mas.
- Comentarios en espanol, simples y sin sobre explicar. Recuerda que el
  repositorio es publico: nada de datos personales reales, secretos,
  rutas privadas ni referencias internas en el codigo o sus comentarios.
- Identificadores en ingles; textos de UI en espanol.
- Sin emojis en ninguna parte: codigo, comentarios, commits ni docs.
- Todo archivo de codigo lleva la cabecera de la AGPL-3.0 (ver cualquier
  archivo existente; adapta la primera linea si el archivo cambia de rol).

## Datos de prueba

- Tests y fixtures usan valores sinteticos construidos en runtime
  (`rut_dv()`, concatenaciones, `marker()`), nunca literales que parezcan
  datos reales.
- Si este entorno tiene los hooks de pii-guard activos, la salida de las
  herramientas llega enmascarada y los marcadores que escribes se
  restauran a valores reales en disco. Consecuencias: no confies en la
  inspeccion visual de archivos de prueba, confia en el resultado de la
  suite; y evita escribir literales con forma de marcador `<<ENTIDAD_N>>`
  en codigo fuente.

## Tests

- `python3 -m unittest discover -s tests` debe quedar en verde antes de
  cada commit. La logica de la app vive en `app/logic.py`, separada de la
  UI, precisamente para poder testearla sin pantalla.

## Commits

- Conventional commits (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`).
- Commits pequenos y funcionales: cada uno deja el arbol compilable y
  los tests en verde.

## Dependencias

- Gestion de paquetes Python con `uv`, nunca con `pip`.
- PyGObject no se instala por uv/pip (compilaria C contra GLib): viene
  del sistema (`dnf install python3-gobject gtk4 libadwaita`) o de Nix.

## Limites del repositorio

- Sin snippets ni referencias a la configuracion de niri (binds,
  window-rules): eso vive en la config personal del usuario, no aqui.
- El mapa marcador-valor es solo en memoria; no se persiste nunca.
