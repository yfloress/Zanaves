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
"""Fuzz del NER: mini-historias aleatorias, con y sin datos plantados.

Genera historias con un RNG sembrado y las pasa por el pipeline completo
de la app. Las oraciones limpias no llevan ningun dato personal: toda
deteccion en ellas es un falso positivo. Las planteadas llevan valores
sinteticos construidos en runtime (RUT, correo, telefono, tarjeta,
personas, ciudades): cada uno que no se detecte se reporta como
faltante. La semilla se imprime para reproducir cualquier corrida.

Uso:
    .venv/bin/python bench/fuzz.py -n 300     # corrida aleatoria
    .venv/bin/python bench/fuzz.py --seed 42  # reproducible
    python3 bench/fuzz.py                     # solo regex
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "core"))
sys.path.insert(0, str(BASE / "app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import engine  # noqa: E402
import ner_worker  # noqa: E402
from bench import dv_tarjeta, rut_puntos  # noqa: E402
from logic import MaskSession  # noqa: E402

CFG = engine.load_config()

# ---------------------------------------------------------------------------
# Bancos de palabras: todo inventado, nada es un dato real.
# ---------------------------------------------------------------------------

PALABRAS = [
    "proyecto", "presupuesto", "reunion", "informe", "cuaderno", "maleta",
    "horario", "pizarra", "almuerzo", "biblioteca", "pasaje", "paquete",
    "estimacion", "calendario", "carpeta", "expediente", "feriado", "turno",
    "compra", "pago", "envio", "acta", "memo", "plazo", "aviso", "curso",
]
CORTESIA = ["saludos", "cordialmente", "atentamente", "gracias", "hola"]
MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "octubre", "noviembre", "diciembre",
]
DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
ORGS = [
    "Ministerio de Hacienda", "Servicio de Impuestos Internos",
    "Direccion del Trabajo", "Superintendencia de Pensiones",
    "Juzgado de Letras", "Correos de Chile", "Registro Civil",
]
NOMBRES = [
    "Camila", "Rodrigo", "Valentina", "Matias", "Isidora", "Tomas",
    "Catalina", "Nicolas", "Javiera", "Cristobal", "Macarena", "Benjamin",
]
APELLIDOS = [
    "Rojas", "Soto", "Pinto", "Munoz", "Vergara", "Cifuentes", "Salas",
    "Aravena", "Beltran", "Fuentes", "Valdes", "Sepulveda",
]
CIUDADES = [
    "Santiago", "Valdivia", "Temuco", "Iquique", "Antofagasta", "Rancagua",
    "Copiapo", "Chillan", "La Serena", "Puerto Montt", "Ovalle", "Melipilla",
]
CALLES = [
    "Amunategui", "Canto del Lago", "Los Lirios", "El Roble", "La Palmilla",
    "Del Parque", "Los Aromos", "San Nicolas",
]
DOMINIOS = ["correo.cl", "miweb.cl", "datos.cl", "oficina.gob.cl"]


# ---------------------------------------------------------------------------
# Oraciones limpias: nada aqui es un dato personal; detectar algo es FP.
# ---------------------------------------------------------------------------

def s_periodo(r: random.Random) -> str:
    return "El {} {} de {} se reviso el {}.".format(
        r.choice(DIAS).capitalize(), r.randint(1, 28), r.choice(MESES), r.choice(PALABRAS))


def s_montos(r: random.Random) -> str:
    monto = lambda: "${}.{}.{}".format(r.randint(10, 99), r.randint(100, 999), r.randint(100, 999))
    return "El total fue {} y el abono {} quedo registrado.".format(monto(), monto())


def s_version(r: random.Random) -> str:
    return "Se actualizo el sistema a v{}.{}.{} sin problemas.".format(
        r.randint(1, 20), r.randint(0, 30), r.randint(0, 40))


def s_orden(r: random.Random) -> str:
    return "El pedido {} llego antes que la {} del turno {}.".format(
        r.randint(10000, 99999), r.choice(PALABRAS), r.randint(100, 999))


def s_cortesia(r: random.Random) -> str:
    return "{}, quedo atento al {} del {}.".format(
        r.choice(CORTESIA).capitalize(), r.choice(PALABRAS), r.choice(MESES))


def s_pais(r: random.Random) -> str:
    return "El envio sale desde {} con destino a {}.".format(
        r.choice(sorted(ner_worker.PAISES)).capitalize(),
        r.choice(sorted(ner_worker.PAISES)).capitalize())


def s_org(r: random.Random) -> str:
    return "El {} pidio el {} a tiempo.".format(r.choice(ORGS), r.choice(PALABRAS))


def s_comun(r: random.Random) -> str:
    return "La {} quedo junto al {} del {} y nadie reclamo.".format(
        r.choice(PALABRAS), r.choice(PALABRAS), r.choice(PALABRAS))


def s_hora(r: random.Random) -> str:
    return "La {} inicio a las {}:{} y duro {} minutos.".format(
        r.choice(PALABRAS), r.randint(8, 20), r.randint(10, 59), r.randint(20, 120))


LIMPIAS = [s_periodo, s_montos, s_version, s_orden, s_cortesia, s_pais, s_org, s_comun, s_hora]


# ---------------------------------------------------------------------------
# Oraciones plantadas: valores sinteticos en runtime con su tramo esperado.
# ---------------------------------------------------------------------------

Esperado = tuple[int, int, str, str]  # (inicio, fin, entidad, valor)


def p_persona_ciudad(r: random.Random) -> tuple[str, list[Esperado]]:
    persona = r.choice(NOMBRES) + " " + r.choice(APELLIDOS)
    ciudad = r.choice(CIUDADES)
    texto = "{} vive en {} desde {}.".format(persona, ciudad, r.choice(MESES))
    return texto, [
        (texto.index(persona), texto.index(persona) + len(persona), "PERSON", persona),
        (texto.index(ciudad), texto.index(ciudad) + len(ciudad), "LOCATION", ciudad),
    ]


def p_contacto(r: random.Random) -> tuple[str, list[Esperado]]:
    email = (r.choice(NOMBRES).lower() + "." + r.choice(APELLIDOS).lower()
             + "@" + r.choice(DOMINIOS))
    fono = " ".join(["+56", "9", str(r.randint(1000, 9999)), str(r.randint(1000, 9999))])
    texto = "Escribenos a {} o al {} de la oficina.".format(email, fono)
    return texto, [
        (texto.index(email), texto.index(email) + len(email), "EMAIL", email),
        (texto.index(fono), texto.index(fono) + len(fono), "PHONE_CL", fono),
    ]


def p_rut(r: random.Random) -> tuple[str, list[Esperado]]:
    valor = rut_puntos(str(r.randint(10_000_000, 99_999_999)))
    texto = "El cliente con RUT {} aprobo el {}.".format(valor, r.choice(PALABRAS))
    return texto, [(texto.index(valor), texto.index(valor) + len(valor), "RUT", valor)]


def p_tarjeta(r: random.Random) -> tuple[str, list[Esperado]]:
    base = "45" + "".join(str(r.randint(0, 9)) for _ in range(13))  # 15 digitos
    d = base + dv_tarjeta(base)  # DV de Luhn: 16 en total
    valor = "-".join(d[i:i + 4] for i in range(0, 16, 4))
    texto = "Pago con tarjeta {} el {}.".format(valor, r.choice(DIAS))
    return texto, [(texto.index(valor), texto.index(valor) + len(valor), "CREDIT_CARD", valor)]


def p_firma(r: random.Random) -> tuple[str, list[Esperado]]:
    persona = r.choice(NOMBRES) + " " + r.choice(APELLIDOS)
    calle = r.choice(CALLES) + " " + str(r.randint(100, 4999))
    ciudad = r.choice(CIUDADES)
    texto = "Firma: {}, {} {}, {}.".format(persona, calle, ciudad, r.choice(PALABRAS))
    return texto, [
        (texto.index(persona), texto.index(persona) + len(persona), "PERSON", persona),
        (texto.index(calle), texto.index(calle) + len(calle), "LOCATION", calle),
        (texto.index(ciudad), texto.index(ciudad) + len(ciudad), "LOCATION", ciudad),
    ]


def p_minuscula(r: random.Random) -> tuple[str, list[Esperado]]:
    persona = (r.choice(NOMBRES) + " " + r.choice(APELLIDOS)).lower()
    texto = "a {} le paso lo mismo con el {}.".format(persona, r.choice(PALABRAS))
    return texto, [
        (texto.index(persona), texto.index(persona) + len(persona), "PERSON", persona),
    ]


def p_celular(r: random.Random) -> tuple[str, list[Esperado]]:
    fono = " ".join(["9", str(r.randint(1000, 9999)), str(r.randint(1000, 9999))])
    texto = "Su celular {} no contesto.".format(fono)
    return texto, [
        (texto.index(fono), texto.index(fono) + len(fono), "PHONE_CL", fono),
    ]


PLANTADAS = [
    p_persona_ciudad, p_contacto, p_rut, p_tarjeta, p_firma, p_minuscula, p_celular,
]


# ---------------------------------------------------------------------------
# Historias y evaluacion
# ---------------------------------------------------------------------------

def historia(r: random.Random) -> tuple[str, list[Esperado]]:
    oraciones: list[str] = []
    esperados: list[Esperado] = []
    for _ in range(r.randint(2, 4)):
        if r.random() < 0.4:
            texto, exp = r.choice(PLANTADAS)(r)
            base = sum(len(o) + 1 for o in oraciones)
            esperados.extend((base + ini, base + fin, ent, val) for ini, fin, ent, val in exp)
        else:
            texto = r.choice(LIMPIAS)(r)
        oraciones.append(texto)
    return " ".join(oraciones), esperados


def cruzar(esperados: list[Esperado], hallazgos: list[engine.Finding]):
    """Devuelve (aciertos, faltantes, falsos, con_etiqueta_distinta).

    Un hallazgo cubre un tramo esperado si solapa al menos la mitad.
    Preferimos el hallazgo de la entidad correcta; si solo hay uno de
    otra entidad que cubre el tramo, el valor igual quedo enmascarado
    (p. ej. una persona etiquetada como lugar): cuenta como acierto con
    etiqueta distinta.
    """
    usados = set()
    faltantes: list[Esperado] = []
    aciertos = 0
    etiqueta_distinta = 0
    for ini, fin, ent, _val in esperados:
        mejor, solape, correcta = -1, 0, False
        for i, f in enumerate(hallazgos):
            if i in usados:
                continue
            ov = min(fin, f.end) - max(ini, f.start)
            if ov > solape or (ov == solape and f.entity == ent and not correcta):
                mejor, solape, correcta = i, ov, f.entity == ent
        if solape * 2 >= (fin - ini):
            usados.add(mejor)
            aciertos += 1
            if not correcta:
                etiqueta_distinta += 1
        else:
            faltantes.append((ini, fin, ent, _val))
    falsos = [f for i, f in enumerate(hallazgos) if i not in usados]
    return aciertos, faltantes, falsos, etiqueta_distinta


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", type=int, default=150, help="numero de historias")
    ap.add_argument("--seed", type=int, default=None, help="semilla para reproducir")
    args = ap.parse_args()

    seed = args.seed if args.seed is not None else random.randrange(2**32)
    r = random.Random(seed)
    print("semilla: {}".format(seed))

    ner_model = None
    try:
        from ner import NerModel
        ner_model = NerModel(CFG.get("ner", {}).get("model", "es_core_news_md"))
    except Exception as exc:  # sin venv o sin modelo: cae a regex
        print("fuzz: NER no disponible ({}); midiendo solo regex\n".format(exc),
              file=sys.stderr)

    stats = Counter()  # (entidad, tipo) -> n, con tipo en {oro, fn, fp}
    fp_valores = Counter()
    fn_valores = Counter()
    ejemplos_fn: list[str] = []
    ejemplos_fp: list[str] = []

    for _ in range(args.n):
        texto, esperados = historia(r)
        sesion = MaskSession(ner=ner_model)
        _m, hallazgos = sesion.mask(texto, CFG)
        _aciertos, faltantes, falsos, mal_etiquetados = cruzar(esperados, hallazgos)
        for _ini, _fin, ent, _val in esperados:
            stats[(ent, "oro")] += 1
        stats[("etiqueta", "distinta")] += mal_etiquetados
        for _ini, _fin, ent, val in faltantes:
            stats[(ent, "fn")] += 1
            fn_valores[(ent, val.lower())] += 1
            if len(ejemplos_fn) < 8:
                ejemplos_fn.append("[{}] {} :: {}".format(ent, val, texto[:110]))
        for f in falsos:
            stats[(f.entity, "fp")] += 1
            fp_valores[(f.entity, f.value.lower())] += 1
            if len(ejemplos_fp) < 8:
                ejemplos_fp.append("[{}] {} :: {}".format(f.entity, f.value, texto[:110]))

    if ner_model is not None:
        ner_model.close()

    # Resumen por entidad: los aciertos son el oro menos los faltantes.
    print("{:<14}{:>6}{:>6}{:>6}{:>6}".format("entidad", "oro", "TP", "FN", "FP"))
    print("-" * 38)
    total = [0, 0, 0]
    for ent in sorted({e for e, tipo in stats if tipo != "distinta"}):
        oro = stats[(ent, "oro")]
        fn, fp = stats[(ent, "fn")], stats[(ent, "fp")]
        print("{:<14}{:>6}{:>6}{:>6}{:>6}".format(ent, oro, oro - fn, fn, fp))
        total[0] += oro
        total[1] += fn
        total[2] += fp
    print("-" * 38)
    print("plantados: {} | faltantes: {} | falsos positivos: {}".format(*total))
    print("enmascarados con etiqueta distinta: {}".format(stats[("etiqueta", "distinta")]))

    if fn_valores:
        print("\nfaltantes mas frecuentes (entidad, valor):")
        for (ent, val), n in fn_valores.most_common(10):
            print("  x{}  {}: {}".format(n, ent, val))
        print("\nejemplos:")
        for e in ejemplos_fn:
            print("  " + e)
    if fp_valores:
        print("\nfalsos positivos mas frecuentes (entidad, valor):")
        for (ent, val), n in fp_valores.most_common(10):
            print("  x{}  {}: {}".format(n, ent, val))
        print("\nejemplos:")
        for e in ejemplos_fp:
            print("  " + e)

    return 0


if __name__ == "__main__":
    sys.exit(main())
