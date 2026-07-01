"""Schema validation helpers for jskc_runtime.

The package ships two schemas:

  * ``report-content-input.schema.json`` — AI draft input contract.
  * ``content.schema.json``              — envelope.content contract.

Both are loaded lazily so importing ``jskc_runtime`` does not pay the
``jsonschema`` cost unless validation is actually requested.
"""
from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from . import PACKAGE_ROOT
from .errors import ContentPreflightError

SCHEMAS_DIR = PACKAGE_ROOT / "schemas"
INPUT_SCHEMA_PATH = SCHEMAS_DIR / "report-content-input.schema.json"
CONTENT_SCHEMA_PATH = SCHEMAS_DIR / "content.schema.json"


@lru_cache(maxsize=4)
def _load_schema(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_report_content_input_schema() -> dict:
    """Return a defensive copy of the canonical AI draft input schema."""
    return deepcopy(_load_schema(str(INPUT_SCHEMA_PATH)))


def _validator(schema: dict):
    # Imported here to keep ``import jskc_runtime`` cheap.
    from jsonschema import Draft202012Validator
    return Draft202012Validator(schema)


def _format_errors(errors) -> list[dict]:
    out: list[dict] = []
    for err in sorted(errors, key=lambda e: list(e.absolute_path)):
        path = list(err.absolute_path)
        entry: dict = {
            "path": "/".join(str(p) for p in path) or "$",
            "message": err.message,
            "validator": err.validator,
            "schema_path": "/".join(str(p) for p in err.absolute_schema_path),
        }
        # Include validator_value when available (e.g. minLength → 40)
        try:
            entry["validator_value"] = err.validator_value
        except AttributeError:
            pass
        out.append(entry)
    return out


def validate_report_content_input(data: dict) -> list[dict]:
    """Validate AI draft input against ``report-content-input.schema.json``.

    Returns a list of errors (empty when valid). Does not raise; callers
    decide whether to translate to HTTP 422 or invoke a retry.
    """
    schema = _load_schema(str(INPUT_SCHEMA_PATH))
    v = _validator(schema)
    return _format_errors(v.iter_errors(data))


def validate_envelope_content(content: dict) -> list[dict]:
    """Validate the ``envelope.content`` block against ``content.schema.json``.

    Use this in template-service to verify what came over the wire is a
    well-formed v2 envelope.
    """
    schema = _load_schema(str(CONTENT_SCHEMA_PATH))
    v = _validator(schema)
    return _format_errors(v.iter_errors(content))


def assert_input_or_raise(data: dict) -> None:
    errs = validate_report_content_input(data)
    if errs:
        raise ContentPreflightError(
            f"report_content input schema failed with {len(errs)} error(s)",
            details=errs,
        )
