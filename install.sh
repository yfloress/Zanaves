#!/usr/bin/env bash
set -euo pipefail

# Zanaves install script.
# Deja todo listo para lanzar: launcher en ~/.local/bin, entrada de escritorio
# con la ruta real y, si hay uv, el NER (Presidio) dentro de .venv.
#
# Usage:
#   ./install.sh               # instala todo (NER incluido si hay uv)
#   ./install.sh --no-ner      # solo regex, sin descargar el modelo
#   ./install.sh --uninstall   # quita launcher y entrada de escritorio
#   ./install.sh --help
#
# El repo no se copia ni se mueve: el launcher apunta a esta carpeta, asi que
# `git pull` actualiza la app sin reinstalar. Si mueves el repo de sitio,
# vuelve a correr ./install.sh.

APP="zanaves"
REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
BIN="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"

log()  { printf '\n\033[1;32m[+] %s\033[0m\n' "$*"; }
warn() { printf '\n\033[1;33m[!] %s\033[0m\n' "$*"; }
info() { printf '     %s\n' "$*"; }
die()  { printf '\n\033[1;31m[!] %s\033[0m\n' "$*" >&2; exit 1; }

usage() {
    cat <<EOF
Zanaves installer: launcher, entrada de escritorio y NER opcional.

Usage:
  ./install.sh              Instala en ~/.local (sin root)
  ./install.sh --no-ner     Omitir Presidio (la app queda solo con regex)
  ./install.sh --uninstall  Quitar launcher y entrada de escritorio

Notas:
  - El repo no se copia: el launcher apunta a esta carpeta. Actualizar
    es \`git pull\` + lanzar; tras mover el repo, reinstalar.
  - El NER (~500 MB) vive en .venv dentro del repo (ignorado por git).
EOF
}

check_python() {
    command -v python3 >/dev/null 2>&1 || die "python3 no encontrado"
    python3 -c "import sys; sys.exit(sys.version_info < (3, 11))" \
        || die "necesitas python3 >= 3.11"
    python3 -c "import gi; gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1')" 2>/dev/null \
        || warn "GTK4/libadwaita no disponibles con este python: dnf install python3-gobject gtk4 libadwaita"
}

install_launcher() {
    mkdir -p "${BIN}"
    cat > "${BIN}/${APP}" <<LAUNCHER
#!/usr/bin/env sh
# Generado por Zanaves install.sh: ejecuta la app desde el repo.
# El NER (si hay .venv) corre aparte; el GUI siempre usa el python del sistema.
REPO_DIR="${REPO_DIR}"
: "\${GSK_RENDERER:=cairo}"
export GSK_RENDERER
exec python3 "\${REPO_DIR}/app/zanaves.py" "\$@"
LAUNCHER
    chmod 755 "${BIN}/${APP}"
    info "${BIN}/${APP}"
}

install_desktop() {
    mkdir -p "${APP_DIR}"
    sed "s|^Exec=.*|Exec=${BIN}/${APP}|" "${REPO_DIR}/${APP}.desktop" \
        > "${APP_DIR}/${APP}.desktop"
    chmod 644 "${APP_DIR}/${APP}.desktop"
    info "${APP_DIR}/${APP}.desktop"
}

install_icon() {
    [ -f "${REPO_DIR}/assets/${APP}.svg" ] || return 0
    local hicolor="${HOME}/.local/share/icons/hicolor"
    mkdir -p "${hicolor}/scalable/apps"
    # Sin icon.theme, GTK puede ignorar el hicolor del usuario por completo.
    # Preferimos copiar el canonico del sistema; si no existe, uno minimo.
    if [ ! -f "${hicolor}/icon.theme" ]; then
        if [ -f "/usr/share/icons/hicolor/icon.theme" ]; then
            cp /usr/share/icons/hicolor/icon.theme "${hicolor}/icon.theme"
        else
            printf '%s\n' \
                "[Icon Theme]" \
                "Name=Hicolor" \
                "Comment=Fallback icon theme" \
                "Directories=scalable/apps,scalable/mimetypes,48x48/apps,64x64/apps,128x128/apps" \
                > "${hicolor}/icon.theme"
        fi
    fi
    install -m644 "${REPO_DIR}/assets/${APP}.svg" "${hicolor}/scalable/apps/${APP}.svg"
    info "${hicolor}/scalable/apps/${APP}.svg"
    command -v gtk-update-icon-cache >/dev/null 2>&1 \
        && gtk-update-icon-cache -q -f -t "${hicolor}" >/dev/null 2>&1 || true
}

ner_model() {
    # El modelo vive en la config ([ner] model); la del usuario gana a defaults.
    local model=""
    local f
    for f in "${HOME}/.config/zanaves/config.toml" "${REPO_DIR}/core/defaults.toml"; do
        if [ -f "$f" ]; then
            model="$(sed -n 's/^model *= *"\([^"]*\)".*/\1/p' "$f" | head -1)"
            [ -n "$model" ] && break
        fi
    done
    printf '%s' "${model:-es_core_news_md}"
}

install_ner() {
    if ! command -v uv >/dev/null 2>&1; then
        warn "uv no encontrado: NER omitido (la app funciona igual con regex)"
        return 0
    fi
    local model
    model="$(ner_model)"
    local venv_py="${REPO_DIR}/.venv/bin/python"

    # Venv y spaCy solo si faltan (un venv a medio instalar se recrea entero).
    # El NER corre en su propio proceso con un python gestionado por uv:
    # el del sistema suele ir por delante de las wheels de spaCy y forzaria
    # compilar (preshed, blis...). Con 3.12 todo llega como wheel.
    if ! [ -x "${venv_py}" ] || ! "${venv_py}" -c "import spacy" >/dev/null 2>&1; then
        ( cd "${REPO_DIR}"
          uv python install 3.12
          uv venv --python 3.12 --clear
          uv pip install spacy )
    fi
    # El modelo configurado, si falta.
    if "${venv_py}" -c "import ${model}" >/dev/null 2>&1; then
        info "NER ya instalado (modelo ${model})"
    else
        ( cd "${REPO_DIR}"
          uv pip install "https://github.com/explosion/spacy-models/releases/download/${model}-3.8.0/${model}-3.8.0-py3-none-any.whl" )
        info "Modelo ${model} instalado en ${REPO_DIR}/.venv"
    fi
}

update_caches() {
    command -v update-desktop-database >/dev/null 2>&1 \
        && update-desktop-database "${APP_DIR}" >/dev/null 2>&1 || true
}

uninstall() {
    rm -f "${BIN}/${APP}" "${APP_DIR}/${APP}.desktop" "${ICON_DIR}/${APP}.svg"
    info "Quitados launcher, entrada de escritorio e icono."
    warn "El repo y su .venv no se tocan; borra ${REPO_DIR}/.venv para liberar el NER."
    exit 0
}

for arg in "$@"; do
    case "$arg" in
        -h | --help) usage; exit 0 ;;
        --uninstall) uninstall ;;
    esac
done

WITH_NER=1
for arg in "$@"; do
    [ "$arg" = "--no-ner" ] && WITH_NER=0
done

log "Instalando Zanaves (${REPO_DIR})..."
check_python
install_launcher
install_desktop
install_icon
[ "${WITH_NER}" -eq 1 ] && install_ner
update_caches

log "Listo. Lanza con: ${APP}"
info "En tu menu de aplicaciones aparece como Zanaves."
info "Desinstala con: ./install.sh --uninstall"
