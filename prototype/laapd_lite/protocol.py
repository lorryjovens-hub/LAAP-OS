from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None

SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "contracts" / "v0.1" / "body-event.schema.json"
)


class ProtocolError(ValueError):
    pass


_validator = None


def _get_validator():
    global _validator
    if jsonschema is None:
        raise RuntimeError("jsonschema is required: python3 -m pip install jsonschema")
    if _validator is None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        _validator = jsonschema.Draft202012Validator(schema)
    return _validator


def validate_event(event: Any) -> None:
    errors = sorted(_get_validator().iter_errors(event), key=str)
    if errors:
        first = errors[0]
        raise ProtocolError(f"{first.json_path}: {first.message}")
