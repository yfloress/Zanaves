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
"""Logica de la app, independiente de GTK: testeable sin pantalla."""

from __future__ import annotations

import sys

import engine


def _overlaps(f: engine.Finding, others: list[engine.Finding]) -> bool:
    return any(f.start < o.end and o.start < f.end for o in others)


class MaskSession:
    """Estado de la sesion: mapa de marcadores y valores excluidos por el usuario."""

    def __init__(self, ner=None) -> None:
        self.smap = engine.SessionMap()
        self.excluded: set[str] = set()
        self.ner = ner

    def reset(self) -> None:
        """Borra el mapa de marcadores y las exclusiones (el NER se conserva)."""
        self.smap.clear()
        self.excluded.clear()

    def mask(self, text: str, cfg: dict) -> tuple[str, list[engine.Finding]]:
        """Enmascara el texto; los valores excluidos quedan tal cual.

        Si hay un NER activo, agrega sus hallazgos descartando los que se
        solapen con las regex (mas precisas). Devuelve (texto enmascarado,
        todos los hallazgos) para que la UI pueda ofrecer una casilla por
        deteccion. Solo los hallazgos activos reciben token; los excluidos
        quedan con token vacio.
        """
        findings = engine.find(text, cfg)
        if self.ner is not None:
            try:
                extra = self.ner.find(text)
            except Exception:  # proceso NER caido: se desactiva y seguimos con regex
                print("zanaves: NER desactivado tras un error", file=sys.stderr)
                self.ner = None
                extra = []
            extra = [f for f in extra if not _overlaps(f, findings)]
            findings = sorted(findings + extra, key=lambda f: f.start)
        active = [f for f in findings if f.value not in self.excluded]
        masked = engine.mask_findings(text, active, self.smap)
        return masked, findings

    def restore(self, text: str) -> tuple[str, int]:
        """Reemplaza los marcadores de la sesion por sus valores reales."""
        return engine.restore_text(text, self.smap)
