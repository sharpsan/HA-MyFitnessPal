"""Static guard for the pure data-handling module."""

from __future__ import annotations

import ast
from pathlib import Path

MODEL = Path(__file__).parents[1] / "custom_components" / "myfitnesspal" / "model.py"


def test_model_imports_no_homeassistant_or_mfp_api() -> None:
    tree = ast.parse(MODEL.read_text(encoding="utf-8"))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            imported.append(node.module or "")
    for name in imported:
        root = name.split(".")[0]
        assert root not in {"homeassistant", "mfp_api"}, name
