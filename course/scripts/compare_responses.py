"""Compare exact captured status/JSON by case; fail on empty/missing/duplicate cases."""

import argparse
import difflib
import json
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("before", type=Path)
p.add_argument("after", type=Path)
a = p.parse_args()


def read(path):
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    result = {row["case"]: row for row in rows}
    if not result or len(result) != len(rows):
        raise ValueError(f"{path}: empty or duplicate case identifiers")
    return result


before, after = read(a.before), read(a.after)
if before != after:
    left = json.dumps(before, sort_keys=True, indent=2).splitlines()
    right = json.dumps(after, sort_keys=True, indent=2).splitlines()
    print(
        "\n".join(
            difflib.unified_diff(
                left, right, fromfile=str(a.before), tofile=str(a.after)
            )
        )
    )
    raise SystemExit(1)
print(
    json.dumps(
        {
            "verdict": "equal",
            "cases": len(before),
            "status_differences": 0,
            "json_differences": 0,
        }
    )
)
