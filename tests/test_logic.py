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
"""Tests de la logica de la app, sin depender de GTK."""

import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "core"))
sys.path.insert(0, str(BASE / "app"))
import engine as g  # noqa: E402
from logic import MaskSession  # noqa: E402

CFG = g.load_config()


def marker(entity: str, n: int) -> str:
    return "<<{}_{:d}>>".format(entity, n)


def rut(body: str) -> str:
    return "{}-{}".format(body, g.rut_dv(body))


class StubNer:
    """NER falso para testear la integracion sin spaCy."""

    def __init__(self, *findings: g.Finding) -> None:
        self._findings = list(findings)

    def find(self, _text: str) -> list[g.Finding]:
        return self._findings


class StubNerRoto:
    """NER que revienta: simula un proceso caido."""

    def find(self, _text: str) -> list[g.Finding]:
        raise RuntimeError("proceso muerto")


class TestNerEnSesion(unittest.TestCase):
    def test_ner_roto_se_desactiva_y_sigue_con_regex(self):
        s = MaskSession(ner=StubNerRoto())
        masked, findings = s.mask("correo a@b.cl", CFG)
        self.assertEqual(masked, "correo " + marker("EMAIL", 1))
        self.assertEqual([f.entity for f in findings], ["EMAIL"])
        self.assertIsNone(s.ner)

    def test_hallazgos_ner_se_enmascaran(self):
        s = MaskSession(ner=StubNer(g.Finding(20, 35, "PERSON", "Nombre Apellido")))
        text = "correo a@b.cl firma Nombre Apellido"
        masked, findings = s.mask(text, CFG)
        expected = "correo " + marker("EMAIL", 1) + " firma " + marker("PERSON", 1)
        self.assertEqual(masked, expected)
        self.assertEqual([f.entity for f in findings], ["EMAIL", "PERSON"])
        self.assertEqual(s.restore(masked)[0], text)

    def test_ner_solapado_con_regex_se_descarta(self):
        solapado = g.Finding(7, 9, "PERSON", "a@b")
        s = MaskSession(ner=StubNer(solapado))
        masked, findings = s.mask("correo a@b.cl", CFG)
        self.assertEqual([f.entity for f in findings], ["EMAIL"])
        self.assertEqual(masked, "correo " + marker("EMAIL", 1))

    def test_exclusion_aplica_a_hallazgos_ner(self):
        s = MaskSession(ner=StubNer(g.Finding(20, 35, "PERSON", "Nombre Apellido")))
        s.excluded.add("Nombre Apellido")
        masked, findings = s.mask("correo a@b.cl firma Nombre Apellido", CFG)
        self.assertEqual(masked, "correo " + marker("EMAIL", 1) + " firma Nombre Apellido")
        self.assertEqual(len(findings), 2)

    def test_extra_precalculado_se_integra(self):
        # La UI calcula el NER en un hilo aparte y pasa los hallazgos listos.
        s = MaskSession()
        extra = [g.Finding(20, 35, "PERSON", "Nombre Apellido")]
        text = "correo a@b.cl firma Nombre Apellido"
        masked, findings = s.mask(text, CFG, extra=extra)
        expected = "correo " + marker("EMAIL", 1) + " firma " + marker("PERSON", 1)
        self.assertEqual(masked, expected)
        self.assertEqual([f.entity for f in findings], ["EMAIL", "PERSON"])
        self.assertEqual(s.restore(masked)[0], text)

    def test_extra_vacio_no_llama_al_ner(self):
        # Con extra vacio el NER no se consulta: sin esto, la UI dispararia
        # una pasada de spaCy en el hilo de GTK a cada pausa de tipeo.
        s = MaskSession(ner=StubNerRoto())  # si se llamara, desactivaria el NER
        masked, findings = s.mask("correo a@b.cl", CFG, extra=[])
        self.assertEqual([f.entity for f in findings], ["EMAIL"])
        self.assertIsNotNone(s.ner)


class TestMaskSession(unittest.TestCase):
    def test_enmascara_y_restaura(self):
        s = MaskSession()
        text = "rut {} correo a@b.cl".format(rut("12345678"))
        masked, findings = s.mask(text, CFG)
        expected = "rut " + marker("RUT", 1) + " correo " + marker("EMAIL", 1)
        self.assertEqual(masked, expected)
        self.assertEqual([f.entity for f in findings], ["RUT", "EMAIL"])
        restored, n = s.restore(masked)
        self.assertEqual(restored, text)
        self.assertEqual(n, 2)

    def test_exclusion_por_valor(self):
        s = MaskSession()
        s.excluded.add("a@b.cl")
        masked, findings = s.mask("correo a@b.cl", CFG)
        self.assertEqual(masked, "correo a@b.cl")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].token, "")

    def test_exclusion_recuerda_entre_ediciones(self):
        s = MaskSession()
        s.mask("correo a@b.cl", CFG)
        s.excluded.add("a@b.cl")
        masked, _ = s.mask("correo a@b.cl y ademas c@d.cl", CFG)
        self.assertIn("a@b.cl", masked)
        self.assertIn(marker("EMAIL", 1), masked)

    def test_numeracion_no_se_contamina_al_escribir(self):
        s = MaskSession()
        s.mask("escribe a@b.cl", CFG)
        # el usuario sigue escribiendo y el valor anterior desaparece
        masked, _ = s.mask("escribe c@d.cl", CFG)
        self.assertEqual(masked, "escribe " + marker("EMAIL", 1))

    def test_valores_copiados_no_se_reciclan(self):
        s = MaskSession()
        s.mask("escribe a@b.cl", CFG)
        s.mark_copied()
        masked, _ = s.mask("escribe c@d.cl", CFG)
        self.assertEqual(masked, "escribe " + marker("EMAIL", 2))
        self.assertEqual(s.restore(marker("EMAIL", 1))[0], "a@b.cl")

    def test_exclusion_libera_su_numero(self):
        s = MaskSession()
        s.mask("a@b.cl c@d.cl", CFG)
        s.excluded.add("a@b.cl")
        masked, _ = s.mask("a@b.cl c@d.cl", CFG)
        self.assertEqual(masked, "a@b.cl " + marker("EMAIL", 1))


class TestMarcasManuales(unittest.TestCase):
    def test_manual_se_enmascara_y_restaura(self):
        s = MaskSession()
        s.manual.add("juanito1234")
        text = "la clave es juanito1234 ojo"
        masked, findings = s.mask(text, CFG)
        self.assertEqual(masked, "la clave es " + marker("MANUAL", 1) + " ojo")
        self.assertEqual([f.entity for f in findings], ["MANUAL"])
        self.assertEqual(s.restore(masked)[0], text)

    def test_manual_repite_el_mismo_marcador(self):
        s = MaskSession()
        s.manual.add("juanito1234")
        masked, _ = s.mask("a juanito1234 b juanito1234", CFG)
        expected = "a " + marker("MANUAL", 1) + " b " + marker("MANUAL", 1)
        self.assertEqual(masked, expected)

    def test_manual_no_pisa_deteccion_regex(self):
        s = MaskSession()
        s.manual.add("a@b.cl")
        masked, _ = s.mask("correo a@b.cl", CFG)
        self.assertEqual(masked, "correo " + marker("EMAIL", 1))

    def test_reset_borra_las_marcas_manuales(self):
        s = MaskSession()
        s.manual.add("juanito1234")
        s.reset()
        masked, _ = s.mask("la clave es juanito1234", CFG)
        self.assertEqual(masked, "la clave es juanito1234")

    def test_reset_limpia_mapa_y_exclusiones(self):
        s = MaskSession()
        s.mask("correo a@b.cl", CFG)
        s.excluded.add("a@b.cl")
        s.reset()
        self.assertEqual(s.smap.t2v, {})
        self.assertEqual(s.excluded, set())
        restored, n = s.restore(marker("EMAIL", 1) + " resto")
        self.assertEqual((restored, n), (marker("EMAIL", 1) + " resto", 0))


if __name__ == "__main__":
    unittest.main()
