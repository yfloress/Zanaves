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
"""Tests del modulo NER: sin Presidio instalado deben quedar en verde."""

import importlib.util
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "core"))
sys.path.insert(0, str(BASE / "app"))
import ner  # noqa: E402

import engine as g  # noqa: E402


class TestNerDisponible(unittest.TestCase):
    def test_available_refleja_la_instalacion(self):
        tiene = importlib.util.find_spec("presidio_analyzer") is not None
        self.assertEqual(ner.available(), tiene)

    def test_entidades_fijas(self):
        self.assertEqual(ner.ENTITIES, ("PERSON", "LOCATION"))


class TestNerFormato(unittest.TestCase):
    def test_findings_usan_el_formato_del_motor(self):
        """El contrato de NerModel: engine.Finding con span valido."""
        f = g.Finding(0, 4, "PERSON", "Juan")
        self.assertEqual((f.start, f.end, f.entity, f.value), (0, 4, "PERSON", "Juan"))


if __name__ == "__main__":
    unittest.main()
