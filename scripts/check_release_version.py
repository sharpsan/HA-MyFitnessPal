#!/usr/bin/env python3
"""Check that the version is written in one place: the manifest."""

from __future__ import annotations

import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "myfitnesspal"
MANIFEST = COMPONENT / "manifest.json"
CARD = COMPONENT / "frontend" / "ha-myfitnesspal-card.js"
VERSION = re.compile(r"\d+\.\d+\.\d+(?:[-.]?(?:a|b|rc|dev)\.?\d+)?")


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


version = json.loads(MANIFEST.read_text(encoding="utf-8")).get("version")
if not isinstance(version, str) or not VERSION.fullmatch(version):
    fail("manifest.json has no valid version")

# Nothing else may repeat it: the card gets it from its own address.
for path in sorted(COMPONENT.rglob("*")):
    if path == MANIFEST or path.suffix not in {".py", ".js", ".json"}:
        continue
    if version in path.read_text(encoding="utf-8"):
        fail(f"{path.relative_to(ROOT)} repeats the version {version!r}")

if (COMPONENT / "frontend" / "ha-myfitnesspal-loader.js").exists():
    fail("the frontend loader is back; the card is loaded directly")

if 'customElements.define("ha-myfitnesspal-card"' not in CARD.read_text(
    encoding="utf-8"
):
    fail("card module does not register ha-myfitnesspal-card")

print(f"Release wiring OK: {version}")
