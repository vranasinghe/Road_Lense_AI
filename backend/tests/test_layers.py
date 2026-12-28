"""Counting and analytics must stay free of web, model and image code."""

import ast
from pathlib import Path

import pytest

import app

ROOT = Path(app.__file__).parent
STANDARD = {"collections", "dataclasses", "enum", "math"}
ALLOWED = {
    "analytics/counting": {"app.vision.types", "app.analytics.counting"},
    "analytics": {"app.vision.types", "app.analytics"},
}


@pytest.mark.parametrize("layer", ALLOWED)
def test_layer_imports(layer):
    files = list((ROOT / layer).glob("*.py"))
    assert files
    for file in files:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            for name in names:
                known = name.split(".")[0] in STANDARD or any(
                    name == ok or name.startswith(f"{ok}.") for ok in ALLOWED[layer]
                )
                assert known, f"{file.name} imports {name}"
