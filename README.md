<p align="center"><img src="assets/zanaves.svg" width="96" alt="Logo de Zanaves"></p>

# Занавес (Zanaves)

Enmascara datos personales y secretos antes de compartir texto, y
restaura las respuestas que traen marcadores. Todo local, sin red.

Pegas el texto, ves que se detecto (RUT, correos, telefonos, tarjetas,
claves...), desmarcas los falsos positivos y copias la version
sanitaria. Cuando el modelo responde con marcadores como `<<RUT_1>>`,
la vista Restaurar devuelve el texto original. El mapa
marcador-valor vive solo en memoria mientras la app esta abierta.

## Requisitos

- Python >= 3.11
- GTK4 + libadwaita con PyGObject: en Fedora,
  `dnf install python3-gobject gtk4 libadwaita`
- `wl-clipboard` (opcional pero recomendado: sin `wl-copy`, el
  portapapeles puede perder el contenido al cerrar la ventana)

## Uso

```bash
./install.sh    # una sola vez: launcher, menu de apps y NER si hay uv
zanaves         # desde el terminal o desde tu menu de aplicaciones
```

`install.sh` escribe un launcher en `~/.local/bin` que apunta al repo
(sin copiarlo) y genera la entrada de escritorio con la ruta real. El
repo no se mueve de sitio, asi que actualizar es `git pull` y lanzar;
si lo mueves, vuelve a correr `./install.sh`.

- `./install.sh --no-ner`: sin Presidio (arranque ligero, solo regex).
- `./install.sh --uninstall`: quita launcher y entrada de escritorio.

`GSK_RENDERER=cairo` (render por software) va integrado en el launcher,
evita problemas de drivers si el GTK viene de Nix sobre una distro que no
es NixOS, y se puede sobreescribir con tu propia variable de entorno.

Sin instalar nada tambien corre directo:

```bash
GSK_RENDERER=cairo python3 app/zanaves.py   # usa NER solo si .venv existe
```

En la ventana:

- **Enmascarar**: vista previa en vivo mientras escribes; una casilla
  por deteccion (desmarcada, ese valor queda tal cual); resaltado por
  color en el texto original; `Ctrl+Enter` o Copiar para llevar el
  resultado al portapapeles.
- **Enmascarar selección** (`Ctrl+M`): marca a mano lo que tú
  selecciones — para lo que ninguna regex puede adivinar, como una
  contraseña escrita en texto libre. Aparece como deteccion `MANUAL`,
  con su casilla para desmarcarla.
- **Restaurar**: pega la respuesta del modelo con marcadores y obtén el
  texto real. Solo restaura marcadores de la sesion actual.
- **Nueva sesión**: borra el mapa de marcadores y las exclusiones.

El atajo para abrir la ventana (y el `window-rule` flotante de niri)
se configura fuera de este repositorio, en tu config del compositor.

## Configuracion

Los valores por defecto estan en `core/defaults.toml`. Para cambiar
algo, crea `~/.config/zanaves/config.toml` (las listas se suman a las
de defecto, los valores simples se reemplazan):

```toml
[entities]
IPV6 = false            # desactiva un detector

[allowlist]
values = ["*@mi-dominio.cl"]   # nunca se enmascaran
```

## Motor por CLI

El motor se puede usar solo (stdin -> stdout):

```bash
wl-paste | python3 core/engine.py text | wl-copy
```

Escribe por stderr un resumen tipo `RUT, EMAIL×2`.

## Nombres y direcciones (opcional)

Las regex no detectan nombres propios ni direcciones en texto libre. La
app puede cargar spaCy en segundo plano al abrir (mientras carga,
funciona solo con regex, y sin el sigue igual):

```bash
just ner-setup
```

equivalente a:

```bash
uv python install 3.12
uv venv --python 3.12 --clear
uv pip install spacy
uv pip install "https://github.com/explosion/spacy-models/releases/download/es_core_news_lg-3.8.0/es_core_news_lg-3.8.0-py3-none-any.whl"
```

El NER corre en su **propio proceso** con ese python del venv,
gestionado por uv, y la GUI le habla por stdin/stdout. Dos razones:

- El python del sistema suele ir por delante de las wheels de spaCy
  (compilar `preshed`/`blis` de fuente es lento y fragil); con 3.12
  todo llega compilado de fabrica.
- El GUI solo necesita PyGObject, corriendo con cualquier python.

Ajusta la version del modelo a la de tu spaCy (`3.8.0` aqui). Para uno
mas grande y preciso, cambia la config y reinstala — `./install.sh`
instala el modelo que la config pida:

```toml
[ner]
model = "es_core_news_lg"
```

Las detecciones `PERSON` y `LOCATION` aparecen como una casilla mas en
la lista; conviene revisarlas, el NER trae falsos positivos.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Licencia

AGPL-3.0. Las reglas de deteccion provienen del proyecto pii-guard
(mismo autor) y se sincronizan a mano si cambia un detector.
