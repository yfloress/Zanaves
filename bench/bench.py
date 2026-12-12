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
"""Banco de prueba de deteccion: precision y cobertura contra un oro sintetico.

Construye en runtime textos sinteticos etiquetados (ninguno es un dato
real), corre el mismo pipeline que la app (regex + NER) y reporta
precision, cobertura y F1 por entidad. Los casos incluyen trampas
deliberadas: valores que parecen RUT/tarjeta/IP pero no lo son, nombres
de paises que el NER no deberia enmascarar, correos de la allowlist.

Un hallazgo cuenta como acierto si cubre al menos la mitad del tramo del
oro con la misma entidad. Los tramos del oro reflejan la intencion del
producto, no la salida del modelo: lo que falte o sobre se reporta.

Uso:
    python3 bench/bench.py                       # solo regex (stdlib)
    .venv/bin/python bench/bench.py               # pipeline completo
    .venv/bin/python bench/bench.py --model X     # modelo NER alternativo
    .venv/bin/python bench/bench.py --verbose     # detalla FP y FN
"""

from __future__ import annotations

import argparse
import ipaddress
import sys
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "core"))
sys.path.insert(0, str(BASE / "app"))

import engine  # noqa: E402
from logic import MaskSession  # noqa: E402

CFG = engine.load_config()


# ---------------------------------------------------------------------------
# Constructores de valores sinteticos: todo se arma en runtime, sin
# literales que parezcan datos reales en el codigo fuente.
# ---------------------------------------------------------------------------

def rut(body: str) -> str:
    """RUT plano con DV correcto, calculado en runtime."""
    return "{}-{}".format(body, engine.rut_dv(body))


def rut_puntos(body: str) -> str:
    """RUT con puntos: 12345678 -> 12.345.678-5."""
    puntos = body[:-6] + "." + body[-6:-3] + "." + body[-3:]
    return "{}-{}".format(puntos, engine.rut_dv(body))


def rut_puntos_invalido(body: str) -> str:
    """Parece RUT con puntos pero con DV erroneo: no debe detectarse."""
    dv = "0" if engine.rut_dv(body) != "0" else "1"
    puntos = body[:-6] + "." + body[-6:-3] + "." + body[-3:]
    return "{}-{}".format(puntos, dv)


def fono_movil() -> str:
    return " ".join(["+56", "9", "8123", "4567"])


def fono_fijo(ciudad: str) -> str:
    return " ".join(["+56", ciudad, "2345", "6789"])


def celular_corto() -> str:
    """Celular sin codigo de pais: la forma usada en chats."""
    return " ".join(["9", "8765", "4321"])


def correo(usuario: str, dominio: str) -> str:
    return "{}@{}".format(usuario, dominio)


def dv_tarjeta(digitos: str) -> str:
    """Digito verificador de Luhn para los 15 digitos ya fijados."""
    for d in "0123456789":
        if engine.luhn_ok(digitos + d):
            return d
    raise AssertionError("imposible: algun DV siempre es valido")


def tarjeta(digitos15: str, valida: bool = True) -> str:
    """Tarjeta con DV de Luhn (valida) o con DV erroneo (invalida)."""
    correcto = dv_tarjeta(digitos15)
    dv = correcto if valida else ("0" if correcto != "0" else "1")
    d = digitos15 + dv
    return " ".join([d[0:4], d[4:8], d[8:12], d[12:16]])


def ip4(*octetos: int) -> str:
    return ".".join(str(o) for o in octetos)


def ipv6_global() -> str:
    """IPv6 con apariencia publica; se verifica is_global en runtime."""
    for cand in (["2601", "1234", "5678", "1"], ["2801", "20", "30", "40", "ab"]):
        texto = cand[0] + "::" + ":".join(cand[1:])
        if ipaddress.IPv6Address(texto).is_global:
            return texto
    raise AssertionError("ningun candidato ipv6 resulto global")


def token_github() -> str:
    return "ghp_" + "c" * 36


def token_aws() -> str:
    return "AKIA" + "B" * 16


def token_slack() -> str:
    return "xoxb-" + "e" * 12


def jwt_falso() -> str:
    return "eyJ" + "a" * 12 + ".eyJ" + "b" * 12 + "." + "c" * 12


def llave_privada() -> str:
    cuerpo = "\n".join("A" * 12 + str(i) for i in range(2))
    return "\n".join([
        "-----BEGIN OPENSSH PRIVATE KEY-----",
        cuerpo,
        "-----END OPENSSH PRIVATE KEY-----",
    ])


# ---------------------------------------------------------------------------
# Corpus: cada caso es una lista de segmentos (texto, entidad del oro).
# Entidad None significa "aqui no deberia detectarse nada".
# ---------------------------------------------------------------------------

Seg = tuple


def CASO_CORREO():
    return [
        ("Hola, te escribo por lo del presupuesto de la obra.\n", None),
        ("Mi companera ", None),
        ("Camila Rojas", "PERSON"),
        (" te puede ayudar: su correo es ", None),
        (correo("camila.rojas", "correo.cl"), "EMAIL"),
        (", su celular ", None),
        (fono_movil(), "PHONE_CL"),
        (" y su RUT ", None),
        (rut_puntos("12345678"), "RUT"),
        (".\n", None),
        ("La reunion queda en la oficina de ", None),
        ("Amunategui 66", "LOCATION"),
        (", ", None),
        ("Santiago", "LOCATION"),
        (".\nSaludos cordiales.\n", None),
    ]


def CASO_CHAT():
    return [
        ("oe", None),
        (" te cuento que ", None),
        ("maria fernanda", "PERSON"),
        (" me pidio tu numero: ", None),
        (celular_corto(), "PHONE_CL"),
        (". vive en ", None),
        ("Renca", "LOCATION"),
        (" ahora. aviso que llego tipo 7 y media, saludos.\n", None),
    ]


def CASO_DOMICILIO():
    return [
        ("Entrega a domicilio.\n", None),
        ("Destinatario: ", None),
        ("Rodrigo Beltran", "PERSON"),
        ("\nDireccion: ", None),
        ("Los Conquistadores 2450", "LOCATION"),
        (", ", None),
        ("Providencia", "LOCATION"),
        (", ", None),
        ("Santiago", "LOCATION"),
        ("\nFono: ", None),
        (fono_fijo("32"), "PHONE_CL"),
        ("\nMail: ", None),
        (correo("rbeltran.gomez", "correo.cl"), "EMAIL"),
        ("\n", None),
    ]


def CASO_LOG():
    return [
        ("export DB_PASSWORD=", None),
        ("verde-lima-77", "SECRET_ASSIGNMENT"),
        ("\n", None),
        ("El worker usa el token ", None),
        (token_github(), "GITHUB_TOKEN"),
        ("\nAWS_ACCESS_KEY_ID=", None),
        (token_aws(), "AWS_KEY"),
        ("\nbackup: postgres://", None),
        ("admin:S3cr3to-Pwd", "URL_CREDENTIALS"),
        ("@db-produccion:5432/app\n", None),
        ("curl https://api.servicio.example/v1 -H 'Authorization: ", None),
        (token_slack(), "SLACK_TOKEN"),
        ("'\n", None),
        ("bastion: ", None),
        (ip4(203, 10, 20, 30), "IPV4"),
        ("\ninterno: ", None),
        (ip4(10, 0, 3, 12), None),  # IP privada: no debe enmascararse
        ("\nsesion: ", None),
        (jwt_falso(), "JWT"),
        ("\n", None),
        (llave_privada(), "PRIVATE_KEY"),
        ("\nel password: '", None),
        ("verde-lima-77", "SECRET_ASSIGNMENT"),  # tambien es secreto en contexto password:
        ("'\n", None),
    ]


def CASO_TRAMPAS():
    return [
        ("La factura ", None),
        (rut_puntos_invalido("2345678"), None),  # DV erroneo: no debe detectarse
        (" quedo pagada y la boleta ", None),
        (rut("9988776"), "RUT"),
        (".\n", None),
        ("Referencia de pago: ", None),
        ("1234" + "-" + "5678", None),
        (". Numeros de serie: 1234567, 7654321, 1122334.\n", None),
        ("Secretaria ", None),
        (fono_fijo("2"), "PHONE_CL"),
        (" y sucursal ", None),
        ("Valpo", "LOCATION"),
        (" ", None),
        (fono_fijo("32"), "PHONE_CL"),
        (".\n", None),
        ("La tarjeta ", None),
        (tarjeta("453201112222333"), "CREDIT_CARD"),
        (" sigue activa; la vieja ", None),
        (tarjeta("532101112222333", valida=False), None),  # Luhn erroneo
        (" ya expiro.\n", None),
        ("DNS publico: ", None),
        (ipv6_global(), "IPV6"),
        ("\n", None),
    ]


def CASO_FIRMAS():
    return [
        ("El convenio lo firmo ", None),
        ("Veronica Pinto", "PERSON"),
        (" por ", None),
        ("Bienes Nacionales", None),  # organizacion: no debe enmascararse
        (", con sede en ", None),
        ("Vina del Mar", "LOCATION"),
        (", junto a ", None),
        ("Ernesto Munoz", "PERSON"),
        (" de la ", None),
        ("Universidad Catolica", None),  # organizacion: no debe enmascararse
        (".\n", None),
        ("En enero viajaron a ", None),
        ("Puerto Varas", "LOCATION"),
        (" con ", None),
        ("Sebastian", "PERSON"),
        (" y su tia ", None),
        ("Pilar Cuevas", "PERSON"),
        (" para revisar el lote.\n", None),
    ]


def CASO_PAISES():
    return [
        ("Enviamos desde ", None),
        ("Chile", None),  # pais: ruido, no debe enmascararse
        (" hacia ", None),
        ("Argentina", None),
        (" y ", None),
        ("Peru", None),
        (".\n", None),
        ("La clienta ", None),
        ("Pilar Cuevas", "PERSON"),
        (" vive en ", None),
        ("La Florida", "LOCATION"),
        (", ", None),
        ("Santiago", "LOCATION"),
        (".\n", None),
    ]


def CASO_CORREOS():
    return [
        ("Escribenos a ", None),
        (correo("pedrito.gomez+buzon", "miweb.cl"), "EMAIL"),
        (" o a ", None),
        (correo("soporte", "ayuda-empresarial.cl"), "EMAIL"),
        (".\n", None),
        ("Las maquinas escriben desde ", None),
        ("noreply@" + "example.com", None),  # allowlist: no debe enmascararse
        (" y tambien desde ", None),
        ("noreply@" + "correo.cl", None),  # allowlist (noreply@*): no debe enmascararse
        (".\n", None),
        ("Para claves usa ", None),
        ("git@" + "servidor.cl", None),  # allowlist (git@*): no debe enmascararse
        (".\n", None),
    ]


CASOS = [
    ("correo", CASO_CORREO()),
    ("chat", CASO_CHAT()),
    ("domicilio", CASO_DOMICILIO()),
    ("log", CASO_LOG()),
    ("trampas", CASO_TRAMPAS()),
    ("firmas", CASO_FIRMAS()),
    ("paises", CASO_PAISES()),
    ("correos", CASO_CORREOS()),
]


# ---------------------------------------------------------------------------
# Evaluacion
# ---------------------------------------------------------------------------

def construir(segs: list[Seg]) -> tuple[str, list[tuple[int, int, str, str]]]:
    """Une los segmentos y calcula los tramos del oro por posicion."""
    texto = "".join(t for t, _ in segs)
    oro, pos = [], 0
    for t, entidad in segs:
        if entidad:
            oro.append((pos, pos + len(t), entidad, t))
        pos += len(t)
    return texto, oro


def cruzar(oro, hallazgos):
    """Devuelve por entidad [aciertos, falsos_positivos, faltantes].

    Un hallazgo cubre un tramo del oro si ambos tienen la misma entidad y
    el solape es al menos la mitad del tramo del oro. El resto de
    hallazgos cuenta como falso positivo.
    """
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    usados = [False] * len(hallazgos)
    for gs, ge, gent, _gval in oro:
        mejor, solape = -1, 0
        for i, f in enumerate(hallazgos):
            if usados[i] or f.entity != gent:
                continue
            ov = min(ge, f.end) - max(gs, f.start)
            if ov > solape:
                mejor, solape = i, ov
        if solape * 2 >= (ge - gs):
            usados[mejor] = True
            stats[gent][0] += 1
        else:
            stats[gent][2] += 1
    for i, f in enumerate(hallazgos):
        if not usados[i]:
            stats[f.entity][1] += 1
    return stats


def evaluar(ner_model, verbose: bool) -> dict[str, list[int]]:
    total: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for nombre, segs in CASOS:
        texto, oro = construir(segs)
        sesion = MaskSession(ner=ner_model)
        _m, hallazgos = sesion.mask(texto, CFG)
        stats = cruzar(oro, hallazgos)
        for ent, (tp, fp, fn) in stats.items():
            total[ent][0] += tp
            total[ent][1] += fp
            total[ent][2] += fn
        if not verbose:
            continue
        # Detalle: cada tramo del oro sin cobertura y cada hallazgo de mas.
        usados = set()
        for gs, ge, gent, gval in oro:
            cubierto = False
            for i, f in enumerate(hallazgos):
                if f.entity != gent:
                    continue
                ov = min(ge, f.end) - max(gs, f.start)
                if ov > 0 and ov * 2 >= (ge - gs):
                    usados.add(i)
                    cubierto = True
                    break
            if not cubierto:
                print("  FN [{}] {}: {}".format(nombre, gent, gval))
        for i, f in enumerate(hallazgos):
            if i not in usados:
                print("  FP [{}] {}: {}".format(nombre, f.entity, f.value))
    return total


def reportar(total: dict[str, list[int]], con_ner: bool, modelo: str) -> None:
    print("pipeline: {}".format("regex + NER ({})".format(modelo) if con_ner else "solo regex"))
    print()
    print("{:<18}{:>5}{:>6}{:>6}{:>6}{:>6}{:>8}{:>8}{:>8}".format(
        "entidad", "oro", "det", "TP", "FP", "FN", "P", "R", "F1"))
    print("-" * 77)
    suma = [0, 0, 0]
    for ent in sorted(total):
        tp, fp, fn = total[ent]
        oro = tp + fn
        det = tp + fp
        p = tp / det if det else 0.0
        r = tp / oro if oro else 0.0
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        print("{:<18}{:>5}{:>6}{:>6}{:>6}{:>6}{:>8.3f}{:>8.3f}{:>8.3f}".format(
            ent, oro, det, tp, fp, fn, p, r, f1))
        suma[0] += tp
        suma[1] += fp
        suma[2] += fn
    tp, fp, fn = suma
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    print("-" * 77)
    print("{:<18}{:>5}{:>6}{:>6}{:>6}{:>6}{:>8.3f}{:>8.3f}{:>8.3f}".format(
        "TOTAL", tp + fn, tp + fp, tp, fp, fn, p, r, f1))


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--regex", action="store_true", help="sin NER, solo regex")
    ap.add_argument("--model", default=None, help="modelo NER alternativo (p. ej. es_core_news_md)")
    ap.add_argument("--verbose", action="store_true", help="detalla los casos con errores")
    args = ap.parse_args()

    ner_model = None
    modelo = ""
    if not args.regex:
        modelo = args.model or CFG.get("ner", {}).get("model", "es_core_news_md")
        try:
            from ner import NerModel
            ner_model = NerModel(modelo)
        except Exception as exc:  # sin venv o sin modelo: cae a regex
            print("bench: NER no disponible ({}); midiendo solo regex\n".format(exc),
                  file=sys.stderr)

    total = evaluar(ner_model, args.verbose)
    reportar(total, ner_model is not None, modelo)
    if ner_model is not None:
        ner_model.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
