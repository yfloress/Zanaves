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
"""Cliente del NER (spaCy): nombres y direcciones via un proceso aparte.

El NER corre en su propio proceso con el python del venv (.venv/bin/python):
asi usa un python con wheels disponibles aunque el del sistema vaya por
delante (p.ej. 3.15). El modelo se carga una vez y responde por stdin/stdout.
Sin venv, la app funciona igual con las regex.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import engine

WORKER = Path(__file__).resolve().parent / "ner_worker.py"

# Etiquetas de spaCy que reconocemos (espejo de ner_worker.py).
LABELS = {
    "PER": "PERSON",
    "PERSON": "PERSON",
    "LOC": "LOCATION",
    "GPE": "LOCATION",
}


def venv_python() -> Path:
    return Path(__file__).resolve().parent.parent / ".venv" / "bin" / "python"


def available() -> bool:
    """True si hay python ejecutable en el venv (el worker valida el resto)."""
    py = venv_python()
    return py.is_file() and os.access(py, os.X_OK)


class NerModel:
    """Proceso NER persistente: lanza el worker y habla con el por lineas JSON.

    La construccion (carga del modelo) tarda varios segundos: hacerla
    en un hilo, nunca en el hilo principal.
    """

    def __init__(self, model: str) -> None:
        self._proc = subprocess.Popen(
            [str(venv_python()), str(WORKER), model],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        if self._proc.stdout.readline().strip() != "READY":
            self.close()
            raise RuntimeError("el proceso NER no respondio")

    def find(self, text: str) -> list[engine.Finding]:
        self._proc.stdin.write(json.dumps({"text": text}) + "\n")
        self._proc.stdin.flush()
        reply = json.loads(self._proc.stdout.readline())
        if reply.get("error"):
            raise RuntimeError(reply["error"])
        return [
            engine.Finding(f["start"], f["end"], f["entity"], f["value"])
            for f in reply["findings"]
        ]

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.stdin.close()
            self._proc.wait(timeout=5)
