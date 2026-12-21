"""Check databricks.yml against the bundle JSON schema, without a workspace.

Usage:
    databricks bundle schema > /tmp/bundle_schema.json
    python scripts/validate_bundle.py /tmp/bundle_schema.json

`databricks bundle validate` needs a logged-in workspace. This catches typos in
keys and wrong types (for example a for_each task without inputs) offline, so CI
can run it on every pull request.
"""

import json
import sys
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _drop_patterns(node):
    # The CLI schema matches ${var.x} interpolation strings with Go regex
    # (\\p{...}), which Python's re cannot compile. Swap those patterns for an
    # equivalent simple one so enums and types are still enforced.
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "pattern" and isinstance(v, str) and "\\p" in v:
                out[k] = r"\$\{[^}]+\}"
            else:
                out[k] = _drop_patterns(v)
        return out
    if isinstance(node, list):
        return [_drop_patterns(v) for v in node]
    return node


def main(schema_path: str) -> int:
    schema = _drop_patterns(json.loads(Path(schema_path).read_text()))
    bundle = yaml.safe_load((ROOT / "databricks.yml").read_text())
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(bundle), key=lambda e: list(e.path))
    for err in errors:
        where = "/".join(str(p) for p in err.path) or "(root)"
        print(f"{where}: {err.message[:200]}")
    tasks = bundle["resources"]["jobs"]["credit_risk_pipeline"]["tasks"]
    keys = {t["task_key"] for t in tasks}
    for t in tasks:
        for dep in t.get("depends_on", []):
            if dep["task_key"] not in keys:
                errors.append(dep)
                print(f"{t['task_key']}: depends on unknown task {dep['task_key']}")
        path = (t.get("notebook_task") or {}).get("notebook_path") or (
            ((t.get("for_each_task") or {}).get("task") or {}).get("notebook_task") or {}
        ).get("notebook_path")
        if path and not (ROOT / path).exists():
            errors.append(path)
            print(f"{t['task_key']}: notebook {path} not found")
    print("bundle OK" if not errors else f"{len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
