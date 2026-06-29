"""Stage-1 verification: parse schemas + validate the sample structured_content."""
import json
from pathlib import Path

ROOT = Path("/Users/lee/Library/Mobile Documents/com~apple~CloudDocs/个人研发项目/报告大师")

for name in [
    "structured_content.v1.schema.json",
    "template_placeholder.v1.schema.json",
    "report_job_input.v1.schema.json",
]:
    data = json.loads((ROOT / "docs/schemas" / name).read_text(encoding="utf-8"))
    print(f"{name}  id={data.get('$id')}")

sample = json.loads((ROOT / "samples/structured_content.example.json").read_text(encoding="utf-8"))
print("sample contract_version:", sample["contract_version"])
print("sample top-level keys:", sorted(sample.keys()))

try:
    import jsonschema
    schema = json.loads((ROOT / "docs/schemas/structured_content.v1.schema.json").read_text(encoding="utf-8"))
    try:
        jsonschema.validate(sample, schema)
        print("JSONSCHEMA structured_content.example.json: PASS")
    except jsonschema.ValidationError as exc:
        print("JSONSCHEMA: FAIL ->", exc.message)
        print("path:", list(exc.path))
except ImportError:
    print("jsonschema not installed - skipping strict validation")
