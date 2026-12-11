<p align="center"><img src="assets/zanaves.svg" width="120" alt="Zanaves"></p>

<h1 align="center">Занавес</h1>

<p align="center">Zanaves — enmascara datos personales y secretos antes de compartir texto.<br>Todo local. Sin red. Sin cuentas.</p>

---

Pegas texto, ves qué se detectó, desmarcas los falsos positivos y copias la
versión sanitaria. Cuando el modelo responde con marcadores como `<<RUT_1>>`,
la pestaña Restaurar devuelve los valores reales.

**Detecta:** RUT chileno, correos, teléfonos, tarjetas (Luhn), IPs públicas,
claves de API y secretos en configs. Opcionalmente, nombres y direcciones
con spaCy.

## Instalación

Requiere Python >= 3.11 con GTK4 y libadwaita
(Fedora: `dnf install python3-gobject gtk4 libadwaita`).

```bash
git clone https://github.com/yfloress/Zanaves.git
cd Zanaves
./install.sh
```

Queda disponible como `zanaves` y en tu menú de aplicaciones. El NER
(nombres y direcciones, ~500 MB) se instala solo si tienes `uv`;
sin él, la app funciona igual con las regex.

## Uso

- **Enmascarar** — vista previa en vivo, casilla por detección,
  resaltado por color. `Ctrl+Enter` copia al portapapeles.
- **Enmascarar selección** (`Ctrl+M`) — marca a mano lo que ninguna
  regex puede adivinar, como una contraseña escrita en texto libre.
- **Restaurar** — convierte la respuesta del modelo de vuelta al texto real.
- **Nueva sesión** — borra el mapa de marcadores, que vive solo en memoria.

## Configuración

`~/.config/zanaves/config.toml`: activa o desactiva detectores, define la
allowlist de valores que nunca se enmascaran y elige el modelo de NER
(`es_core_news_lg` por defecto).

## Desarrollo

```bash
just test    # suite completa (stdlib pura, corre en cualquier lado)
just run     # lanzar sin instalar
```

El motor también sirve solo, por CLI:

```bash
echo "mi rut es 12.345.678-5" | python3 core/engine.py text
```

## Licencia

AGPL-3.0. Las reglas de detección provienen del proyecto pii-guard
del mismo autor y se sincronizan a mano.
