#!/usr/bin/env python3
# Zanaves — a local tool that masks personal data and secrets in text before you share it.
# Copyright (C) 2026  yfloress
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/agpl-3.0.html>.
"""Zanaves: enmascara datos personales antes de compartir texto.

Requiere GTK4 y libadwaita con PyGObject. El resto es libreria estandar.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

import engine  # noqa: E402
import ner  # noqa: E402
from logic import MaskSession  # noqa: E402

APP_ID = "cl.zanaves.App"
DEBOUNCE_MS = 150
WL_COPY_TIMEOUT = 2
VALUE_SNIPPET = 48

ENTITY_COLORS = {
    "EMAIL": "rgba(98,160,234,0.30)",
    "RUT": "rgba(38,162,105,0.30)",
    "PHONE_CL": "rgba(145,65,172,0.30)",
    "CREDIT_CARD": "rgba(192,28,40,0.30)",
    "IPV4": "rgba(33,144,145,0.30)",
    "IPV6": "rgba(33,144,145,0.30)",
    "PERSON": "rgba(214,143,176,0.30)",
    "LOCATION": "rgba(180,130,90,0.30)",
    "MANUAL": "rgba(120,120,120,0.35)",
}
SECRET_COLOR = "rgba(224,138,25,0.30)"

# Superficie propia para los campos de texto: teñida con el acento del sistema.
# La ventana se pinta opaca por defecto: algunos setups pintan las ventanas
# GTK4 con alpha via CSS de usuario y el compositor difumina lo que asoma.
# ZANAVES_OPAQUE=0 devuelve la ventana al estilo del sistema (translucida).
CSS = b"""
textview.zanaves-field {
    background-color: mix(@window_bg_color, @accent_bg_color, 0.12);
    border-radius: 8px;
    padding: 8px;
}
"""
if os.environ.get("ZANAVES_OPAQUE", "1") != "0":
    CSS += b"""
window {
    --window-bg-color: @window_bg_color;
    --view-bg-color: @view_bg_color;
    background-color: @window_bg_color;
}
"""


class Window(Adw.ApplicationWindow):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.cfg = engine.load_config()
        self.session = MaskSession()
        self.ner_model = None
        self._ner_busy = False
        self._ner_cache: tuple[str, list] = ("", [])
        self._pending_mask = 0
        self._pending_restore = 0

        self.set_title("Zanaves")
        self.set_default_size(640, 640)

        self.mask_page = self._build_mask_page()
        self.restore_page = self._build_restore_page()

        self.stack = Adw.ViewStack()
        self.stack.add_titled_with_icon(
            self.mask_page, "mask", "Enmascarar", "edit-find-replace-symbolic"
        )
        self.stack.add_titled_with_icon(
            self.restore_page, "restore", "Restaurar", "edit-undo-symbolic"
        )

        switcher = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        new_session = Gtk.Button(label="Nueva sesión")
        new_session.connect("clicked", self.on_new_session)

        header = Adw.HeaderBar()
        header.set_title_widget(switcher)
        header.pack_end(new_session)

        # Marca pequena a la izquierda: logo (si esta instalado) + nombre.
        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        if theme.has_icon("zanaves"):
            brand.append(Gtk.Image(icon_name="zanaves", pixel_size=18))
        brand.append(Gtk.Label(label="Zanaves", css_classes=["heading"]))
        header.pack_start(brand)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self.stack)

        self.toast = Adw.ToastOverlay()
        self.toast.set_child(toolbar)
        self.set_content(self.toast)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key_pressed)
        self.add_controller(keys)

        self._start_ner(header)

    # ------------------------------------------------------------------
    # Nombres y direcciones (NER opcional)
    # ------------------------------------------------------------------

    def _start_ner(self, header: Adw.HeaderBar) -> None:
        """Carga el modelo en segundo plano si esta disponible; mientras, solo regex."""
        if not self.cfg.get("ner", {}).get("enabled", True):
            return
        if not ner.available():
            return
        model_name = self.cfg.get("ner", {}).get("model", "es_core_news_md")
        self.ner_spinner = Gtk.Spinner()
        self.ner_spinner.start()
        header.pack_end(self.ner_spinner)
        threading.Thread(target=self._load_ner, args=(model_name,), daemon=True).start()

    def _load_ner(self, model_name: str) -> None:
        try:
            model = ner.NerModel(model_name)
        except Exception:  # dependencias o modelo rotos: la app sigue con regex
            model = None
        GLib.idle_add(self._ner_ready, model)

    def _ner_ready(self, model) -> bool:
        self.ner_spinner.stop()
        self.ner_spinner.set_visible(False)
        if model is None:
            self.toast.add_toast(Adw.Toast.new("No se pudo cargar el modelo de nombres"))
        else:
            # El modelo lo maneja la UI en un hilo aparte: session.ner queda
            # vacio y los hallazgos llegan a mask() como `extra` ya calculados.
            self.ner_model = model
            self.schedule_mask_refresh()
            self.toast.add_toast(Adw.Toast.new("Nombres y direcciones activos"))
        return False

    def _ner_take(self, text: str) -> list:
        """Hallazgos NER del texto actual; si no hay, dispara el calculo."""
        if self.ner_model is None or not text.strip():
            return []
        if self._ner_cache[0] == text:
            return self._ner_cache[1]
        self._ner_fetch(text)
        return []

    def _ner_fetch(self, text: str) -> None:
        """Pide hallazgos al proceso NER fuera del hilo de GTK.

        El modelo `lg` tarda decimas por pasada: correrlo en el hilo
        principal congelaria la ventana a cada pausa de tipeo.
        """
        if self._ner_busy:
            return
        self._ner_busy = True

        def work() -> None:
            try:
                findings = self.ner_model.find(text)
            except Exception:
                findings = None
            GLib.idle_add(self._ner_done, text, findings)

        threading.Thread(target=work, daemon=True).start()

    def _ner_done(self, text: str, findings) -> bool:
        self._ner_busy = False
        if findings is None:  # proceso NER caido: se desactiva y seguimos con regex
            self.ner_model = None
            self.toast.add_toast(Adw.Toast.new("El detector de nombres se detuvo"))
            return False
        self._ner_cache = (text, findings)
        self.schedule_mask_refresh()
        return False

    # ------------------------------------------------------------------
    # Paginas
    # ------------------------------------------------------------------

    def _build_mask_page(self) -> Gtk.Box:
        self.input = self._make_text_view(editable=True)
        self.input.get_buffer().connect("changed", self.schedule_mask_refresh)
        self.output = self._make_text_view(editable=False)

        self.detections_label = Gtk.Label(label="Detecciones", halign=Gtk.Align.START, css_classes=["title-4"])
        self.detections_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.detections_scroll = Gtk.ScrolledWindow(min_content_height=150)
        self.detections_scroll.set_child(self.detections_list)
        self._set_detections_visible(False)

        copy_btn = Gtk.Button(label="Copiar", css_classes=["suggested-action"])
        copy_btn.connect("clicked", self.on_copy_mask)

        manual_btn = Gtk.Button(label="Enmascarar selección", css_classes=["flat"])
        manual_btn.connect("clicked", self.on_mask_selection)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.append(self._section_row("Texto original", manual_btn))
        box.append(self._scrolled(self.input))
        box.append(self.detections_label)
        box.append(self.detections_scroll)
        box.append(self._section_row("Resultado", copy_btn))
        box.append(self._scrolled(self.output))
        return box

    def _build_restore_page(self) -> Gtk.Box:
        self.restore_input = self._make_text_view(editable=True)
        self.restore_input.get_buffer().connect("changed", self.schedule_restore_refresh)
        self.restore_output = self._make_text_view(editable=False)
        self.restore_label = Gtk.Label(label="Texto restaurado", halign=Gtk.Align.START, css_classes=["title-4"])

        copy_btn = Gtk.Button(label="Copiar", css_classes=["suggested-action"])
        copy_btn.connect("clicked", self.on_copy_restore)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.append(self._section_row("Texto con marcadores"))
        box.append(self._scrolled(self.restore_input))
        box.append(self._section_row("Texto restaurado", copy_btn))
        box.append(self._scrolled(self.restore_output))
        return box

    # ------------------------------------------------------------------
    # Constructores de widgets
    # ------------------------------------------------------------------

    @staticmethod
    def _make_text_view(editable: bool) -> Gtk.TextView:
        css = ["zanaves-field"] + ([] if editable else ["monospace"])
        view = Gtk.TextView(
            editable=editable,
            cursor_visible=editable,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            css_classes=css,
        )
        view.set_vexpand(True)
        return view

    @staticmethod
    def _scrolled(view: Gtk.TextView) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow(min_content_height=180)
        scroll.set_child(view)
        return scroll

    @staticmethod
    def _section_row(title: str, action: Gtk.Widget | None = None) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        label = Gtk.Label(label=title, halign=Gtk.Align.START, hexpand=True, css_classes=["title-4"])
        row.append(label)
        if action is not None:
            row.append(action)
        return row

    # ------------------------------------------------------------------
    # Enmascarar: vista previa en vivo
    # ------------------------------------------------------------------

    def schedule_mask_refresh(self, *_args) -> None:
        if self._pending_mask:
            GLib.Source.remove(self._pending_mask)
        self._pending_mask = GLib.timeout_add(DEBOUNCE_MS, self.mask_refresh)

    def mask_refresh(self) -> bool:
        self._pending_mask = 0
        text = self._buffer_text(self.input)
        masked, findings = self.session.mask(text, self.cfg, extra=self._ner_take(text))
        self._active_count = sum(1 for f in findings if f.token)
        self.output.get_buffer().set_text(masked)
        self._apply_tags(findings)
        self._rebuild_detections(findings)
        return False

    def _apply_tags(self, findings: list[engine.Finding]) -> None:
        for entity in {f.entity for f in findings}:
            self._entity_tag(entity)
        buf = self.input.get_buffer()
        start, end = buf.get_bounds()
        buf.remove_all_tags(start, end)
        for f in findings:
            buf.apply_tag_by_name(
                f.entity,
                buf.get_iter_at_offset(f.start),
                buf.get_iter_at_offset(f.end),
            )

    def _entity_tag(self, entity: str) -> None:
        """Crea (una sola vez) el Gtk.TextTag de cada entidad en la entrada."""
        buf = self.input.get_buffer()
        if buf.get_tag_table().lookup(entity) is None:
            color = Gdk.RGBA()
            color.parse(ENTITY_COLORS.get(entity, SECRET_COLOR))
            tag = Gtk.TextTag.new(entity)
            tag.set_property("background-rgba", color)
            buf.get_tag_table().add(tag)

    def _rebuild_detections(self, findings: list[engine.Finding]) -> None:
        child = self.detections_list.get_first_child()
        while child:
            self.detections_list.remove(child)
            child = self.detections_list.get_first_child()

        for f in findings:
            snippet = f.value if len(f.value) <= VALUE_SNIPPET else f.value[:VALUE_SNIPPET] + "..."
            row = Adw.ActionRow(title=f.entity, subtitle=snippet)
            check = Gtk.CheckButton()
            check.set_active(f.value not in self.session.excluded)
            check.connect("toggled", self.on_toggle, f.value)
            row.add_prefix(check)
            self.detections_list.append(row)

        self.detections_label.set_label(
            "Detecciones ({})".format(len(findings)) if findings else "Detecciones"
        )
        self._set_detections_visible(bool(findings))

    def _set_detections_visible(self, visible: bool) -> None:
        self.detections_label.set_visible(visible)
        self.detections_scroll.set_visible(visible)

    def on_toggle(self, check: Gtk.CheckButton, value: str) -> None:
        if check.get_active():
            self.session.excluded.discard(value)
        elif value in self.session.manual:
            # Desmarcar una marca manual la descarta (no se re-detecta sola).
            self.session.manual.discard(value)
            self.session.excluded.add(value)
        else:
            self.session.excluded.add(value)
        self.schedule_mask_refresh()

    # ------------------------------------------------------------------
    # Restaurar
    # ------------------------------------------------------------------

    def schedule_restore_refresh(self, *_args) -> None:
        if self._pending_restore:
            GLib.Source.remove(self._pending_restore)
        self._pending_restore = GLib.timeout_add(DEBOUNCE_MS, self.restore_refresh)

    def restore_refresh(self) -> bool:
        self._pending_restore = 0
        restored, count = self.session.restore(self._buffer_text(self.restore_input))
        self.restore_output.get_buffer().set_text(restored)
        self.restore_label.set_label(
            "Texto restaurado ({})".format(count) if count else "Texto restaurado"
        )
        return False

    # ------------------------------------------------------------------
    # Copiar, sesion y atajos
    # ------------------------------------------------------------------

    @staticmethod
    def _buffer_text(view: Gtk.TextView) -> str:
        buf = view.get_buffer()
        start, end = buf.get_bounds()
        return buf.get_text(start, end, False)

    def on_key_pressed(self, _ctl, keyval: int, _code: int, state: Gdk.ModifierType) -> bool:
        if state & Gdk.ModifierType.CONTROL_MASK and keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self.stack.get_visible_child() is self.restore_page:
                self.on_copy_restore()
            else:
                self.on_copy_mask()
            return True
        if state & Gdk.ModifierType.CONTROL_MASK and keyval in (Gdk.KEY_m, Gdk.KEY_M):
            if self.stack.get_visible_child() is self.mask_page:
                self.on_mask_selection()
            return True
        return False

    def on_mask_selection(self, *_args) -> None:
        """Marca como MANUAL el texto seleccionado en la entrada."""
        bounds = self.input.get_buffer().get_selection_bounds()
        if not bounds:
            self.toast.add_toast(Adw.Toast.new("Selecciona primero el texto a enmascarar"))
            return
        value = self.input.get_buffer().get_text(bounds[0], bounds[1], False)
        if not value.strip():
            return
        self.session.manual.add(value)
        self.schedule_mask_refresh()

    def on_copy_mask(self, *_args) -> None:
        self.session.mark_copied()
        count = self._active_count
        msg = "Copiado: {} enmascarados".format(count) if count else "Copiado sin detecciones"
        self._copy(self._buffer_text(self.output), msg)

    def on_copy_restore(self, *_args) -> None:
        self._copy(self._buffer_text(self.restore_output), "Copiado")

    def _copy(self, text: str, msg: str) -> None:
        if not text:
            return

        warning = ""
        if shutil.which("wl-copy"):
            try:
                subprocess.run(["wl-copy"], input=text.encode(), timeout=WL_COPY_TIMEOUT, check=True)
            except (OSError, subprocess.SubprocessError):
                self.get_clipboard().set_text(text)
                warning = " (wl-copy fallo, se uso el portapapeles)"
        else:
            self.get_clipboard().set_text(text)
            warning = " (sin wl-copy, el texto se pierde al cerrar)"

        self.toast.add_toast(Adw.Toast.new(msg + warning))

    def on_new_session(self, *_args) -> None:
        self.session.reset()
        self.mask_refresh()
        self.restore_refresh()
        self.toast.add_toast(Adw.Toast.new("Sesión limpiada"))

    def offer_paste(self) -> None:
        """Al abrir: ofrece cargar el texto que ya esta en el portapapeles."""

        def loaded(clip: Gdk.Clipboard, result) -> None:
            try:
                text = clip.read_text_finish(result)
            except GLib.Error:
                return
            if not text or not text.strip() or text == self._buffer_text(self.input):
                return

            def chosen(dialog: Adw.MessageDialog, res) -> None:
                if dialog.choose_finish(res) == "yes":
                    self.input.get_buffer().set_text(text)

            dialog = Adw.MessageDialog(
                heading="¿Pegar el portapapeles?",
                body="El texto ya presente en el portapapeles se carga en la ventana.",
            )
            dialog.add_response("no", "No")
            dialog.add_response("yes", "Pegar")
            dialog.set_response_appearance("yes", Adw.ResponseAppearance.SUGGESTED)
            dialog.set_default_response("yes")
            dialog.choose(self, None, chosen)

        self.get_clipboard().read_text_async(None, loaded)


def on_activate(app: Adw.Application) -> None:
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        # Por encima del gtk.css del usuario: es el unico camino para ganar
        # en la cascada de GTK4, que no tiene manejo de importance.
        Gtk.STYLE_PROVIDER_PRIORITY_USER + 1,
    )
    win = app.get_active_window()
    if win is None:
        win = Window(application=app)
    win.present()
    win.offer_paste()


def main() -> int:
    app = Adw.Application(application_id=APP_ID)
    if hasattr(app, "set_default_icon_name"):  # GTK >= 4.10
        app.set_default_icon_name("zanaves")
    app.connect("activate", on_activate)
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
