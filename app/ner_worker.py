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
"""Proceso NER: carga spaCy una vez y responde hallazgos en lineas JSON.

Lo lanza ner.py con el python del venv (.venv/bin/python), desacoplado
del python del GUI. Termina solo cuando el GUI cierra su stdin.
"""

import json
import re
import sys

# Etiquetas de spaCy en espanol (y sus equivalentes) a entidades de Zanaves.
LABELS = {
    "PER": "PERSON",
    "PERSON": "PERSON",
    "LOC": "LOCATION",
    "GPE": "LOCATION",
}

_HAS_DIGIT = re.compile(r"\d")

# Identificador de sistema (todo mayusculas, digitos y guiones bajos).
_MAYUS_ID = re.compile(r"^[A-Z0-9_]+$")

# Paises: el nombre del pais no es un dato personal; enmascararlo es ruido.
PAISES = {
    "alemania", "argentina", "bolivia", "brasil", "canada", "chile", "china",
    "colombia", "corea", "ecuador", "eeuu", "espana", "estados unidos",
    "europa", "francia", "holanda", "inglaterra", "italia", "japon", "mexico",
    "paraguay", "peru", "reino unido", "rusia", "sudafrica", "uruguay", "usa",
    "venezuela",
}

# Palabras de correspondencia y calendario que el modelo a veces etiqueta
# como lugar o persona cuando van con mayuscula inicial.
RUIDO = {
    "abril", "agosto", "atentamente", "cordialmente", "diciembre", "directora",
    "director", "domingo", "enero", "estimada", "estimado", "estimados",
    "febrero", "gerente", "gracias", "hola", "jefe", "jueves", "julio",
    "junio", "lunes", "martes", "marzo", "mayo", "miercoles", "noviembre", "octubre",
    "presidente", "presidenta", "saludos", "septiembre", "setiembre",
    "sabado", "secretaria", "secretario", "viernes",
}

# Prefijos de organizaciones: nada que empiece asi es un dato personal.
ORGANIZACIONES = {
    "asesoria", "banco", "clinica", "colegio", "comercial", "constructora",
    "corporacion", "correos", "direccion", "empresa", "fundacion",
    "gobierno", "hospital", "instituto", "juzgado", "ministerio",
    "municipalidad", "servicio", "sindicato", "superintendencia",
    "universidad",
}

# El modelo devuelve a veces el articulo pegado al hallazgo ("El Domingo").
_ARTICULO = re.compile(r"^(?:el|la|los|las)\s+", re.IGNORECASE)


def plausible(value: str) -> bool:
    """Filtra falsos positivos tipicos del NER en texto informal.

    Un token suelto que mezcla letras y digitos (claves, usuarios, IDs)
    no es ni persona ni lugar; un identificador todo en mayusculas
    tampoco. Los paises, las palabras de cortesia o de calendario y las
    organizaciones son ruido, no datos personales; las listas se
    consultan tambien sin el articulo inicial ("El Domingo" -> "domingo").
    """
    bajo = value.lower()
    if bajo in PAISES or bajo in RUIDO:
        return False
    sin_articulo = _ARTICULO.sub("", bajo)
    if sin_articulo != bajo and (sin_articulo in PAISES or sin_articulo in RUIDO):
        return False
    palabras = sin_articulo.split()
    # Dias y meses con fecha pegada ("El Sabado 22 de marzo"): es una
    # fecha, no un lugar. Solo cuenta como fecha si todo lo que sigue
    # al dia son numeros, "de" u otra palabra de calendario; asi no se
    # toca con calles tipo "Domingo Santa Maria 1234".
    if palabras and palabras[0] in RUIDO:
        resto = palabras[1:]
        if all(p.isdigit() or p == "de" or p in RUIDO for p in resto):
            return False
    if palabras and palabras[0] in ORGANIZACIONES:
        return False
    if len(value.split()) == 1:
        return not (_HAS_DIGIT.search(value) or _MAYUS_ID.match(value))
    return True


def es_nombre(ent) -> bool:
    """Veto del tagger: descarta entidades cuya raiz no es nombre propio.

    El NER etiqueta a veces palabras comunes capitalizadas al inicio de
    una oracion ("Firma: ...", "Pago con tarjeta") como persona o lugar.
    El tagger del mismo pipeline ya analizo cada token: si la raiz del
    span no es PROPN, la etiqueta del NER no es confiable.
    """
    return ent.root.pos_ == "PROPN"


def main() -> None:
    model = sys.argv[1] if len(sys.argv) > 1 else "es_core_news_md"
    import spacy

    nlp = spacy.load(model)
    print("READY", flush=True)

    for line in sys.stdin:
        try:
            text = json.loads(line)["text"]
            findings = [
                {
                    "start": ent.start_char,
                    "end": ent.end_char,
                    "entity": LABELS[ent.label_],
                    "value": value,
                }
                for ent in nlp(text).ents
                if ent.label_ in LABELS and es_nombre(ent)
                for value in (text[ent.start_char:ent.end_char],)
                if plausible(value)
            ]
            reply = {"findings": findings}
        except Exception as exc:  # una linea mala no tumba el proceso
            reply = {"error": str(exc)}
        print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
