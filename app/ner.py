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
"""Deteccion de nombres y direcciones con Presidio (opcional).

Solo se usa en la app: los hooks se quedan con las regex rapidas. Si
Presidio o el modelo de spaCy no estan disponibles, la app funciona
igual con las detecciones por regex.
"""

from __future__ import annotations

import engine

ENTITIES = ("PERSON", "LOCATION")


def available() -> bool:
    """True si las dependencias de NER estan instaladas."""
    try:
        import importlib.util

        return importlib.util.find_spec("presidio_analyzer") is not None
    except (ImportError, ValueError):
        return False


class NerModel:
    """AnalyzerEngine de Presidio con el modelo de spaCy dado.

    La construccion es lenta (varios segundos): hacerla en un hilo.
    """

    def __init__(self, model: str) -> None:
        from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        from presidio_analyzer.predefined_recognizers import SpacyRecognizer

        provider = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "es", "model_name": {"spacy": model}}],
        })
        registry = RecognizerRegistry()
        registry.add_recognizer(SpacyRecognizer(supported_language="es"))
        self._analyzer = AnalyzerEngine(
            nlp_engine=provider.create_engine(),
            registry=registry,
            supported_languages=["es"],
        )

    def find(self, text: str) -> list[engine.Finding]:
        """Devuelve hallazgos PERSON/LOCATION, sin solapamientos entre ellos."""
        findings = [
            engine.Finding(r.start, r.end, r.entity_type, text[r.start:r.end])
            for r in self._analyzer.analyze(text=text, language="es")
            if r.entity_type in ENTITIES
        ]
        return sorted(findings, key=lambda f: f.start)
