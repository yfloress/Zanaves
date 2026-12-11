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

import engine


class MaskSession:
    """Estado de la sesion: mapa de marcadores y valores excluidos por el usuario."""

    def __init__(self) -> None:
        self.smap = engine.SessionMap()
        self.excluded: set[str] = set()

    def reset(self) -> None:
        """Borra el mapa de marcadores y las exclusiones."""
        self.smap.clear()
        self.excluded.clear()

    def mask(self, text: str, cfg: dict) -> tuple[str, list[engine.Finding]]:
        """Enmascara el texto; los valores excluidos quedan tal cual.

        Devuelve (texto enmascarado, todos los hallazgos) para que la UI
        pueda ofrecer una casilla por deteccion. Solo los hallazgos activos
        reciben token; los excluidos quedan con token vacio.
        """
        findings = engine.find(text, cfg)
        active = [f for f in findings if f.value not in self.excluded]
        masked = engine.mask_findings(text, active, self.smap)
        return masked, findings

    def restore(self, text: str) -> tuple[str, int]:
        """Reemplaza los marcadores de la sesion por sus valores reales."""
        return engine.restore_text(text, self.smap)
