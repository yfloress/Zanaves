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
"""Tests del NER: sin venv ni spaCy instalados deben quedar en verde."""

import os
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "core"))
sys.path.insert(0, str(BASE / "app"))
import ner  # noqa: E402


class TestNerDisponible(unittest.TestCase):
    def test_available_refleja_el_venv(self):
        py = ner.venv_python()
        tiene = py.is_file() and os.access(py, os.X_OK)
        self.assertEqual(ner.available(), tiene)


class TestEtiquetas(unittest.TestCase):
    def test_mapa_cubre_espanol_e_ingles(self):
        self.assertEqual(ner.LABELS["PER"], "PERSON")
        self.assertEqual(ner.LABELS["LOC"], "LOCATION")
        self.assertEqual(ner.LABELS["GPE"], "LOCATION")

    def test_worker_y_cliente_coinciden(self):
        # El worker corre en el venv: su mapa de etiquetas se duplica a proposito,
        # estos tests avisan si alguna vez divergen.
        import importlib.util

        spec = importlib.util.spec_from_file_location("ner_worker", BASE / "app" / "ner_worker.py")
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        self.assertEqual(worker.LABELS, ner.LABELS)

    def test_plausible_filtra_tokens_sueltos_con_digitos(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("ner_worker", BASE / "app" / "ner_worker.py")
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        self.assertFalse(worker.plausible("juanito1234"))
        self.assertTrue(worker.plausible("Providencia 1234"))
        self.assertTrue(worker.plausible("Juan Perez"))

    def test_plausible_filtra_paises_y_cortesias(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("ner_worker", BASE / "app" / "ner_worker.py")
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        self.assertFalse(worker.plausible("Chile"))
        self.assertFalse(worker.plausible("Estados Unidos"))
        self.assertFalse(worker.plausible("Saludos"))
        self.assertFalse(worker.plausible("Secretaria"))
        self.assertTrue(worker.plausible("Valpo"))
        self.assertTrue(worker.plausible("Providencia"))

    def test_plausible_filtra_identificadores_en_mayusculas(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("ner_worker", BASE / "app" / "ner_worker.py")
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        self.assertFalse(worker.plausible("AWS_ACCESS_KEY_ID"))
        self.assertTrue(worker.plausible("Camila Rojas"))

    def test_plausible_filtra_articulos_y_organizaciones(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("ner_worker", BASE / "app" / "ner_worker.py")
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        self.assertFalse(worker.plausible("El Domingo"))
        self.assertFalse(worker.plausible("El Sabado 16"))
        self.assertFalse(worker.plausible("El Sabado 22 de marzo"))
        self.assertFalse(worker.plausible("Ministerio de Hacienda"))
        self.assertFalse(worker.plausible("El Correos de Chile"))
        self.assertTrue(worker.plausible("La Serena"))
        self.assertTrue(worker.plausible("Del Parque 123"))
        self.assertTrue(worker.plausible("Domingo Santa Maria 1234"))


if __name__ == "__main__":
    unittest.main()
