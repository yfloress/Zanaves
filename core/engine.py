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
"""Zanaves: motor de deteccion y enmascarado.

Detecta con regex validadas datos personales y secretos en texto plano,
los reemplaza por marcadores deterministas (<<RUT_1>>) y mantiene el
mapa marcador-valor en memoria para poder restaurarlos.
Solo usa la libreria estandar (Python >= 3.11).

Uso como CLI (stdin -> stdout):
    engine.py text    # texto plano -> texto enmascarado; resumen por stderr
"""
from __future__ import annotations

import argparse
import fnmatch
import ipaddress
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import tomllib

HERE = Path(__file__).resolve().parent
PLACEHOLDER_RE = re.compile(r"<<([A-Z][A-Z0-9_]*?)_(\d+)>>")


# ---------------------------------------------------------------------------
# Configuracion
# ---------------------------------------------------------------------------

def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for key, val in over.items():
        cur = out.get(key)
        if isinstance(cur, dict) and isinstance(val, dict):
            out[key] = _merge(cur, val)
        elif isinstance(cur, list) and isinstance(val, list):
            out[key] = cur + [v for v in val if v not in cur]
        else:
            out[key] = val
    return out


def user_config_path() -> Path:
    env = os.environ.get("ZANAVES_CONFIG")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "zanaves" / "config.toml"


def load_config() -> dict:
    with open(HERE / "defaults.toml", "rb") as fh:
        cfg = tomllib.load(fh)
    path = user_config_path()
    if path.is_file():
        with open(path, "rb") as fh:
            cfg = _merge(cfg, tomllib.load(fh))
    return cfg


# ---------------------------------------------------------------------------
# Validadores
# ---------------------------------------------------------------------------

def rut_dv(body: str) -> str:
    total, factor = 0, 2
    for digit in reversed(body):
        total += int(digit) * factor
        factor = 2 if factor == 7 else factor + 1
    rest = 11 - total % 11
    return {11: "0", 10: "K"}.get(rest, str(rest))


def _valid_rut(m: re.Match) -> bool:
    body = m.group("body").replace(".", "")
    return 1_000_000 <= int(body) <= 99_999_999 and rut_dv(body) == m.group("dv").upper()


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


_CARD_IIN = re.compile(
    r"^(?:4\d{12}(?:\d{3}){0,2}"          # Visa 13/16/19
    r"|5[1-5]\d{14}|2(?:2[2-9]|[3-6]\d|7[01])\d{13}|2720\d{12}"  # Mastercard
    r"|3[47]\d{13}"                        # Amex
    r"|6(?:011|5\d\d)\d{12,15}"            # Discover
    r"|3(?:0[0-5]|[68]\d)\d{11,16})$"      # Diners
)


def _valid_card(m: re.Match) -> bool:
    digits = re.sub(r"\D", "", m.group(0))
    return bool(_CARD_IIN.match(digits)) and luhn_ok(digits)


def _valid_ipv4(m: re.Match) -> bool:
    try:
        return ipaddress.IPv4Address(m.group(0)).is_global
    except ValueError:
        return False


def _valid_ipv6(m: re.Match) -> bool:
    text = m.group(0)
    if sum(1 for g in text.split(":") if g) < 3:
        return False
    try:
        return ipaddress.IPv6Address(text).is_global
    except ValueError:
        return False


def _valid_secret_value(m: re.Match) -> bool:
    val = m.group("val")
    return not (val.startswith(("$", "<<", "{{", "%")) or val.lower() in {
        "changeme", "password", "secret", "xxxxxx", "redacted", "******", "none", "null", "true", "false",
    })


# ---------------------------------------------------------------------------
# Detectores (el orden define la prioridad ante empates)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Detector:
    entity: str
    regex: re.Pattern
    group: str | int = 0
    validator: Callable[[re.Match], bool] | None = None


def _d(entity: str, pattern: str, group: str | int = 0, validator=None, flags: int = 0) -> Detector:
    return Detector(entity, re.compile(pattern, flags), group, validator)


DETECTORS: list[Detector] = [
    _d("PRIVATE_KEY", r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z0-9 ]*PRIVATE KEY-----"),
    _d("ANTHROPIC_KEY", r"\bsk-ant-[A-Za-z0-9_\-]{20,}"),
    _d("OPENAI_KEY", r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}"),
    _d("AWS_KEY", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    _d("GITHUB_TOKEN", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})\b"),
    _d("GOOGLE_API_KEY", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    _d("SLACK_TOKEN", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    _d("STRIPE_KEY", r"\b[sr]k_live_[A-Za-z0-9]{20,}"),
    _d("JWT", r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    _d("URL_CREDENTIALS", r"(?<=://)(?P<val>[^\s:/@]+:[^\s/@]+)(?=@)", "val"),
    _d(
        "SECRET_ASSIGNMENT",
        r"(?m)^[ \t]*(?:export[ \t]+)?[A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|PRIVATE_?KEY|ACCESS_?KEY)"
        r"[A-Z0-9_]*[ \t]*=[ \t]*[\"']?(?P<val>[^\s\"'#()]{6,})(?![(\w])",
        "val", _valid_secret_value,
    ),
    _d(
        "SECRET_ASSIGNMENT",
        r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret)\b"
        r"[\"']?\s*[:=]\s*([\"'])(?P<val>[^\"'\s]{6,})\1",
        "val", _valid_secret_value,
    ),
    _d("EMAIL", r"(?<![\w.+\-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}(?![\w\-])"),
    _d("RUT", r"(?<![\w.\-])(?P<body>\d{1,2}\.\d{3}\.\d{3}|\d{7,8})-(?P<dv>[\dkK])(?![\w\-])", 0, _valid_rut),
    _d(
        "PHONE_CL",
        r"(?<![\w+])(?:\+56[\s.\-]?(?:9|2|[3-7]\d)[\s.\-]?\d{3,4}[\s.\-]?\d{4}"
        r"|(?<!\d)9[\s\-]\d{4}[\s\-]\d{4})(?![\w])",
    ),
    _d("CREDIT_CARD", r"(?<![\w\-])(?:\d[ \-]?){12,18}\d(?![\w\-])", 0, _valid_card),
    _d("IPV4", r"(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\w]|\.\d)", 0, _valid_ipv4),
    _d("IPV6", r"(?<![\w:.])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])", 0, _valid_ipv6),
]

PRIORITY_ENTITIES = {"PRIVATE_KEY", "URL_CREDENTIALS"}


@dataclass
class Finding:
    start: int
    end: int
    entity: str
    value: str
    token: str = ""


def _allowed(value: str, cfg: dict) -> bool:
    low = value.lower()
    return any(fnmatch.fnmatchcase(low, pat.lower()) for pat in cfg.get("allowlist", {}).get("values", []))


def find(text: str, cfg: dict) -> list[Finding]:
    """Devuelve hallazgos sin solapamientos, ordenados por posicion."""
    if not text:
        return []
    enabled = cfg.get("entities", {})
    blocked = [(m.start(), m.end()) for m in PLACEHOLDER_RE.finditer(text)]
    candidates: list[tuple[int, int, int, str, str]] = []
    for prio, det in enumerate(DETECTORS):
        if not enabled.get(det.entity, True):
            continue
        for m in det.regex.finditer(text):
            if det.validator and not det.validator(m):
                continue
            start, end = m.span(det.group)
            value = m.group(det.group)
            if not value or _allowed(value, cfg):
                continue
            candidates.append((start, end, prio, det.entity, value))
    # Primero las entidades "contenedoras"; luego gana el mas largo; ante empate, el de menor indice.
    candidates.sort(key=lambda c: (c[3] not in PRIORITY_ENTITIES, -(c[1] - c[0]), c[2]))
    taken: list[Finding] = []
    for start, end, _prio, entity, value in candidates:
        if any(start < e and s < end for s, e in blocked):
            continue
        if any(start < f.end and f.start < end for f in taken):
            continue
        taken.append(Finding(start, end, entity, value))
    return sorted(taken, key=lambda f: f.start)


# ---------------------------------------------------------------------------
# Mapa de sesion (marcador <-> valor real), solo en memoria
# ---------------------------------------------------------------------------

class SessionMap:
    """Mapa bidireccional entre valores reales y marcadores."""

    def __init__(self) -> None:
        self.v2t: dict[str, str] = {}
        self.t2v: dict[str, str] = {}
        self.counters: dict[str, int] = {}

    def token_for(self, entity: str, value: str) -> str:
        tok = self.v2t.get(value)
        if tok:
            return tok
        n = self.counters.get(entity, 0) + 1
        self.counters[entity] = n
        tok = f"<<{entity}_{n}>>"
        self.v2t[value], self.t2v[tok] = tok, value
        return tok

    def clear(self) -> None:
        self.v2t.clear()
        self.t2v.clear()
        self.counters.clear()


# ---------------------------------------------------------------------------
# Enmascarar / restaurar
# ---------------------------------------------------------------------------

def mask_findings(text: str, findings: list[Finding], smap: SessionMap) -> str:
    """Reemplaza el tramo de cada hallazgo por su marcador de sesion.

    Un hallazgo que ya trae token (asignado por la logica de la app) lo
    conserva; al resto se le asigna uno nuevo del mapa.
    """
    out, last = [], 0
    for f in findings:
        if not f.token:
            f.token = smap.token_for(f.entity, f.value)
        out.append(text[last:f.start])
        out.append(f.token)
        last = f.end
    out.append(text[last:])
    return "".join(out)


def mask_text(text: str, cfg: dict, smap: SessionMap) -> tuple[str, list[Finding]]:
    findings = find(text, cfg)
    return mask_findings(text, findings, smap), findings


def restore_text(text: str, smap: SessionMap) -> tuple[str, int]:
    count = 0

    def rep(m: re.Match) -> str:
        nonlocal count
        real = smap.t2v.get(m.group(0))
        if real is None:
            return m.group(0)
        count += 1
        return real

    return PLACEHOLDER_RE.sub(rep, text), count


def summarize(findings: list[Finding]) -> str:
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.entity] = counts.get(f.entity, 0) + 1
    return ", ".join(f"{k}×{v}" if v > 1 else k for k, v in counts.items())


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cli() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["text"])
    ap.parse_args()
    cfg = load_config()
    masked, findings = mask_text(sys.stdin.read(), cfg, SessionMap())
    sys.stdout.write(masked)
    if findings:
        print(f"zanaves: {summarize(findings)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
