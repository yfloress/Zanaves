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
    """Estado de la sesion: mapa de marcadores y valores excluidos por el usuario.

    Los marcadores se numeran reciclando los numeros libres: al escribir, los
    valores parciales (medio correo, medio nombre) no dejan corridas raras
    como PERSON_2 como primer hallazgo. Los valores que ya viajaron al
    portapapeles se protegen del reciclaje: restaurar debe seguir devolviendo
    lo que se envio de verdad.
    """

    def __init__(self, ner=None) -> None:
        self.smap = engine.SessionMap()
        self.excluded: set[str] = set()
        self.manual: set[str] = set()
        self.ner = ner
        self._copied: set[str] = set()
        self._last_active: list[engine.Finding] = []

    def reset(self) -> None:
        """Borra el mapa de marcadores y las exclusiones (el NER se conserva)."""
        self.smap.clear()
        self.excluded.clear()
        self.manual.clear()
        self._copied.clear()
        self._last_active = []

    def mark_copied(self) -> None:
        """Protege del reciclaje los valores de la ultima salida copiada."""
        self._copied.update(f.value for f in self._last_active)

    def mask(self, text: str, cfg: dict, extra: list[engine.Finding] | None = None) -> tuple[str, list[engine.Finding]]:
        """Enmascara el texto; los valores excluidos quedan tal cual.

        Si hay un NER activo, agrega sus hallazgos descartando los que se
        solapen con las regex (mas precisas). `extra` son hallazgos NER ya
        calculados por quien llama (p. ej. en un hilo aparte); pasar una
        lista vacia evita el llamado al NER. Devuelve (texto enmascarado,
        todos los hallazgos) para que la UI pueda ofrecer una casilla por
        deteccion. Solo los hallazgos activos reciben token; los excluidos
        quedan con token vacio.
        """
        findings = engine.find(text, cfg)
        if extra is None and self.ner is not None:
            try:
                extra = self.ner.find(text)
            except Exception:  # proceso NER caido: se desactiva y seguimos con regex
                print("zanaves: NER desactivado tras un error", file=sys.stderr)
                self.ner = None
                extra = []
        if extra:
            extra = [f for f in extra if not _overlaps(f, findings)]
            findings = sorted(findings + extra, key=lambda f: f.start)

        # Marcas manuales: valores que el usuario selecciono a mano.
        if self.manual:
            extra = []
            for value in self.manual:
                start = 0
                while (i := text.find(value, start)) >= 0:
                    f = engine.Finding(i, i + len(value), "MANUAL", value)
                    if not _overlaps(f, findings):
                        extra.append(f)
                    start = i + len(value)
            findings = sorted(findings + extra, key=lambda f: f.start)

        active = [f for f in findings if f.value not in self.excluded]
        self._last_active = active
        self._assign_tokens(active)
        masked = engine.mask_findings(text, active, self.smap)
        return masked, findings

    def restore(self, text: str) -> tuple[str, int]:
        """Reemplaza los marcadores de la sesion por sus valores reales."""
        return engine.restore_text(text, self.smap)

    def _assign_tokens(self, active: list[engine.Finding]) -> None:
        """Asigna marcadores reciclando numeros libres por entidad.

        Los valores ya copiados conservan su marcador (restaurar debe devolver
        lo que se envio); el resto se renumera compacto en orden de lectura.
        """
        keep = {f.value for f in active} | self._copied
        for val in list(self.smap.v2t):
            if val not in keep:
                tok = self.smap.v2t.pop(val)
                self.smap.t2v.pop(tok, None)

        # Numeros fijos: los de valores que ya viajaron al portapapeles.
        fixed: dict[str, set[int]] = {}
        for val in self._copied:
            tok = self.smap.v2t.get(val)
            if tok:
                entity, _, n = tok[2:-2].rpartition("_")
                fixed.setdefault(entity, set()).add(int(n))

        taken: dict[str, set[int]] = {e: set(ns) for e, ns in fixed.items()}
        seen: dict[str, str] = {}
        for f in active:
            if f.value in self._copied:
                f.token = self.smap.v2t[f.value]
            elif f.value in seen:
                f.token = seen[f.value]
                continue
            else:
                nums = taken.setdefault(f.entity, set())
                n = 1
                while n in nums:
                    n += 1
                nums.add(n)
                f.token = f"<<{f.entity}_{n}>>"
                old = self.smap.v2t.get(f.value)
                if old and old != f.token:
                    self.smap.t2v.pop(old, None)
                self.smap.v2t[f.value] = f.token
                self.smap.t2v[f.token] = f.value
            seen[f.value] = f.token
        self.smap.counters = {e: max(ns) for e, ns in taken.items() if ns}
