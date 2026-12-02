"""Offline four-layer audit for the scoped Pi artifact set (schema, refs, evidence, coverage)."""

import hashlib
import json
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
import yaml

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs/agent/api"
SCHEMAS = ROOT / "course/schemas"
errors = []
ids = set()
parsed = {}


class UniqueLoader(yaml.SafeLoader):
    pass


def mapping(loader, node, deep=False):
    output = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in output:
            raise ValueError(f"duplicate YAML key: {key}")
        output[key] = loader.construct_object(value_node, deep=deep)
    return output


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
schemas = [json.loads(p.read_text()) for p in SCHEMAS.glob("*.json")]
registry = Registry().with_resources(
    (s["$id"], Resource.from_contents(s)) for s in schemas
)


def collect(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"id", "artifact_id"} and isinstance(item, str):
                ids.add(item)
            collect(item)
    elif isinstance(value, list):
        for item in value:
            collect(item)


for path in sorted(DOCS.rglob("*.yaml")):
    label = str(path.relative_to(ROOT))
    try:
        data = yaml.load(path.read_text(), Loader=UniqueLoader)
        schema_path = SCHEMAS / (path.stem + ".schema.json")
        schema = json.loads(schema_path.read_text())
        problems = list(
            Draft202012Validator(schema, registry=registry).iter_errors(data)
        )
        errors.extend(f"{label}: schema {list(p.path)}: {p.message}" for p in problems)
        parsed[path] = data
        collect(data)
    except Exception as exc:
        errors.append(f"{label}: {exc}")

ref_count = 0
evidence_count = 0


def check(value, label):
    global ref_count
    if isinstance(value, dict):
        for key, item in value.items():
            if key.endswith("_ref") or key.endswith("_refs") or key == "related_refs":
                for ref in item if isinstance(item, list) else [item]:
                    ref_count += 1
                    if isinstance(ref, str) and ref not in ids:
                        errors.append(f"{label}: dangling {key}: {ref}")
            if key == "depends_on" and isinstance(item, dict):
                for group in item.values():
                    for ref in group:
                        if ref not in ids:
                            errors.append(f"{label}: dangling dependency {ref}")
            check(item, label)
    elif isinstance(value, list):
        for item in value:
            check(item, label)


for path, data in parsed.items():
    label = str(path.relative_to(ROOT))
    check(data, label)
    for ev in data["evidence"]:
        evidence_count += 1
        if ev["path"]:
            source = (ROOT / ev["path"]).resolve()
            if not source.is_relative_to(ROOT) or not source.exists():
                errors.append(f"{label}: missing/escaping evidence {ev['path']}")
            elif (
                ev["symbol"]
                and source.is_file()
                and ev["symbol"] not in source.read_text()
            ):
                errors.append(f"{label}: evidence symbol absent {ev['symbol']}")

frozen = ROOT / "course/records/frozen-invariants.sha256"
if frozen.exists():
    invariant_path = DOCS / "scopes/by-domain/auth-response/invariants.yaml"
    if (
        hashlib.sha256(invariant_path.read_bytes()).hexdigest()
        != frozen.read_text().strip()
    ):
        errors.append("protected invariants changed since baseline freeze")

warnings = [
    "Semantic evidence and whole-repository coverage require reviewer judgment.",
    "Live OAuth/database integration remains separate from in-process contracts.",
]
result = dict(
    verdict="fail" if errors else "pass_with_warnings",
    artifact_count=len(parsed),
    ids=len(ids),
    checked_refs=ref_count,
    checked_evidence=evidence_count,
    errors=errors,
    warnings=warnings,
)
print(json.dumps(result, ensure_ascii=False, indent=2))
sys.exit(bool(errors))
