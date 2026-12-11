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
"""Tests del motor. Todos los datos son sinteticos y se construyen en runtime."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import engine as g  # noqa: E402

CFG = g.load_config()


def entities(text):
    return [f.entity for f in g.find(text, CFG)]


def marker(entity: str, n: int) -> str:
    """Construye un marcador esperado sin escribirlo literalmente."""
    return "<<{}_{:d}>>".format(entity, n)


def rut(body: str) -> str:
    return "{}-{}".format(body, g.rut_dv(body))


class TestRut(unittest.TestCase):
    def test_dv(self):
        self.assertEqual(g.rut_dv("12345678"), "5")
        self.assertEqual(g.rut_dv("11111111"), "1")

    def test_formatos_validos(self):
        valores = (
            rut("12345678"),
            rut("11111111"),
            "7.654.321-" + g.rut_dv("7654321"),
        )
        for val in valores:
            with self.subTest(val=val):
                self.assertEqual(entities("rut {} ok".format(val)), ["RUT"])

    def test_dv_incorrecto_no_se_marca(self):
        self.assertEqual(entities("rut 12.345.678-9"), [])

    def test_fechas_y_versiones_no_son_rut(self):
        self.assertEqual(entities("2024-01-15 v1.2.3-4 12345-6"), [])


class TestGenericos(unittest.TestCase):
    def test_email_y_allowlist(self):
        self.assertEqual(entities("a a@b.cl"), ["EMAIL"])
        for ok in ("noreply@anthropic.com", "x@example.com", "git@github.com:u/r.git", "pkg@1.2.3", "@types/node"):
            with self.subTest(ok=ok):
                self.assertEqual(entities(ok), [])

    def test_telefono_cl(self):
        for tel in ("+56 9 6123 4567", "+56 32 123 4567", "+56223344555", "9 6123 4567"):
            with self.subTest(tel=tel):
                self.assertEqual(entities("fono {}.".format(tel)), ["PHONE_CL"])
        self.assertEqual(entities("id 912345678"), [])

    def test_tarjeta_luhn(self):
        self.assertEqual(entities("tarjeta 4111 1111 1111 1111"), ["CREDIT_CARD"])
        self.assertEqual(entities("4111111111111112"), [])
        self.assertEqual(entities("ts 1700000000000"), [])

    def test_ips(self):
        self.assertEqual(entities("ip 190.100.10.5"), ["IPV4"])
        self.assertEqual(entities("192.168.1.1 127.0.0.1 10.0.0.1 0.0.0.0"), [])
        self.assertEqual(entities("ip 2607:f8b0:4005:800::200e"), ["IPV6"])
        self.assertEqual(entities("::1 std::fmt::Display 12:30:45"), [])

    def test_secretos(self):
        cases = {
            "sk-ant-api03-abcdefghijklmnopqrstuvwxyz": "ANTHROPIC_KEY",
            "sk-" + "b" * 24: "OPENAI_KEY",
            "AKIA" + "C" * 16: "AWS_KEY",
            "ghp_" + "d" * 36: "GITHUB_TOKEN",
            "AIza" + "e" * 35: "GOOGLE_API_KEY",
            "xoxb-" + "1234567890": "SLACK_TOKEN",
            "eyJ" + "f" * 10 + ".eyJ" + "g" * 10 + "." + "h" * 10: "JWT",
            "DB_PASSWORD=supersecreto123": "SECRET_ASSIGNMENT",
            'password: "secreto-local-123"': "SECRET_ASSIGNMENT",
        }
        for text, ent in cases.items():
            with self.subTest(text=text[:16]):
                self.assertEqual(entities(text), [ent])

    def test_secretos_falsos_positivos(self):
        for text in ("token = getToken()", "API_KEY=${API_KEY}", "PASSWORD=changeme"):
            with self.subTest(text=text):
                self.assertEqual(entities(text), [])

    def test_url_credentials(self):
        url = "postgres://usuario:clavesuper@db.midominio.cl/app"
        masked, _ = g.mask_text(url, CFG, g.SessionMap())
        self.assertEqual(masked, "postgres://" + marker("URL_CREDENTIALS", 1) + "@db.midominio.cl/app")

    def test_private_key(self):
        pem = (
            "-----BEGIN RSA PRIVATE " + "KEY-----\n"
            + "QUJDRUZH" * 16 + "\n"
            + "-----END RSA PRIVATE " + "KEY-----"
        )
        self.assertEqual(entities(pem), ["PRIVATE_KEY"])


class TestMascara(unittest.TestCase):
    def test_determinista_y_restaurable(self):
        smap = g.SessionMap()
        text = "a a@b.cl b a@b.cl c prueba@correo.cl"
        masked, _ = g.mask_text(text, CFG, smap)
        expected = "a " + marker("EMAIL", 1) + " b " + marker("EMAIL", 1) + " c " + marker("EMAIL", 2)
        self.assertEqual(masked, expected)
        self.assertEqual(g.restore_text(masked, smap)[0], text)

    def test_no_reenmascara_marcadores(self):
        smap = g.SessionMap()
        text = "ya enmascarado: " + marker("EMAIL", 1)
        self.assertEqual(g.mask_text(text, CFG, smap)[0], text)

    def test_exclusion_por_valor(self):
        smap = g.SessionMap()
        text = "rut " + rut("12345678") + " y correo a@b.cl"
        findings = g.find(text, CFG)
        active = [f for f in findings if f.entity != "RUT"]
        expected = "rut " + rut("12345678") + " y correo " + marker("EMAIL", 1)
        self.assertEqual(g.mask_findings(text, active, smap), expected)

    def test_mask_findings_asigna_tokens(self):
        smap = g.SessionMap()
        findings = g.find("a@b.cl", CFG)
        g.mask_findings("a@b.cl", findings, smap)
        self.assertEqual(findings[0].token, marker("EMAIL", 1))

    def test_resumen(self):
        fs = g.find("a@b.cl prueba@correo.cl " + rut("12345678"), CFG)
        self.assertEqual(g.summarize(fs), "EMAIL×2, RUT")


class TestFixture(unittest.TestCase):
    def test_fixture_detecta_todo(self):
        text = (Path(__file__).parent / "fixtures" / "datos_falsos.txt").read_text()
        found = {f.entity for f in g.find(text, CFG)}
        self.assertLessEqual({"RUT", "EMAIL", "PHONE_CL", "CREDIT_CARD", "IPV4", "ANTHROPIC_KEY"}, found)


if __name__ == "__main__":
    unittest.main()
