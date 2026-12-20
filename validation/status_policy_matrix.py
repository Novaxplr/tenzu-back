# -*- coding: utf-8 -*-
"""Differential decision-table harness for the story status refactor.

Why this exists
---------------
The refactor replaces an implicit ``if / elif`` block with a pure policy. The
Django test suite is the final authority, but it needs PostgreSQL and the full
stack. This harness makes the *decision semantics* executable offline:

* ``reference_status_rules.py`` is a frozen transcription of the old block.
* ``status_policy.py`` is the new implementation.
* Both are fed the same 18 update cases and 3 creation cases, covering every
  branch and every legacy sentinel (notably the empty string).
* A small mutation pass checks that the table has teeth: six deliberately
  broken variants of the policy must each be detected.

Run::

    python validation/status_policy_matrix.py

Exit code is 0 only when every case matches and every mutant is killed.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "src" / "stories" / "stories" / "status_policy.py"
ARTIFACTS = ROOT / "validation" / "artifacts"

sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "validation"))

from stories.stories import status_policy  # noqa: E402  (path set above)
from reference_status_rules import (  # noqa: E402
    BOTH_MESSAGE,
    INVALID_STATUS_MESSAGE,
    INVALID_WORKFLOW_MESSAGE,
    NO_STATUSES_MESSAGE,
    Case,
    Outcome,
    Status,
    Story,
    Workflow,
    reference_create,
    reference_update,
)


def uid(n: int) -> UUID:
    return UUID(int=n)


# Fixed identifiers keep the report diffable run after run.
PROJECT = uid(10)
OTHER_PROJECT = uid(11)

W1 = uid(20)  # current workflow
W2 = uid(21)  # target workflow, two statuses
W3 = uid(22)  # workflow of another project
W4 = uid(23)  # target workflow without statuses

S1A = uid(30)  # current status
S1B = uid(31)  # another status of W1
S2A = uid(32)  # first status of W2
S2B = uid(33)  # second status of W2
S3 = uid(34)  # status of W3

STATUSES = {
    S1A: Status(S1A, W1, "To do"),
    S1B: Status(S1B, W1, "Done"),
    S2A: Status(S2A, W2, "Backlog"),
    S2B: Status(S2B, W2, "Review"),
    S3: Status(S3, W3, "Foreign"),
}
WORKFLOWS = {
    W1: Workflow(W1, PROJECT, (STATUSES[S1A], STATUSES[S1B])),
    W2: Workflow(W2, PROJECT, (STATUSES[S2A], STATUSES[S2B])),
    W3: Workflow(W3, OTHER_PROJECT, (STATUSES[S3],)),
    W4: Workflow(W4, PROJECT, ()),
}
STORY = Story(id=uid(100), project_id=PROJECT, workflow_id=W1, status_id=S1A)


@dataclass(frozen=True)
class CreateCase:
    name: str
    workflow_id: UUID
    status_id: UUID | str | None


UPDATE_CASES: tuple[Case, ...] = (
    Case("no_change", STORY),
    Case("empty_status_sentinel", STORY, requested_status_id=""),
    Case("empty_workflow_sentinel", STORY, requested_workflow_id=""),
    Case("both_empty_sentinels", STORY, requested_status_id="", requested_workflow_id=""),
    Case("same_status", STORY, requested_status_id=S1A),
    Case("new_status_same_workflow", STORY, requested_status_id=S1B),
    Case("status_from_other_workflow", STORY, requested_status_id=S2A),
    Case("status_from_other_project", STORY, requested_status_id=S3),
    Case("unknown_status", STORY, requested_status_id=uid(99)),
    Case("same_workflow", STORY, requested_workflow_id=W1),
    Case("workflow_change", STORY, requested_workflow_id=W2),
    Case("workflow_without_statuses", STORY, requested_workflow_id=W4),
    Case("workflow_from_other_project", STORY, requested_workflow_id=W3),
    Case("unknown_workflow", STORY, requested_workflow_id=uid(98)),
    Case("both_ids", STORY, requested_status_id=S1B, requested_workflow_id=W2),
    Case(
        "both_ids_foreign_targets",
        STORY,
        requested_status_id=S2A,
        requested_workflow_id=W3,
    ),
    Case(
        "empty_status_plus_workflow",
        STORY,
        requested_status_id="",
        requested_workflow_id=W2,
    ),
    Case(
        "status_plus_empty_workflow",
        STORY,
        requested_status_id=S1B,
        requested_workflow_id="",
    ),
)

CREATE_CASES: tuple[CreateCase, ...] = (
    CreateCase("create_in_workflow", W1, S1A),
    CreateCase("create_status_of_other_workflow", W1, S2A),
    CreateCase("create_unknown_status", W1, uid(99)),
)


REASON_TO_ERROR = {
    status_policy.RejectionReason.BOTH_STATUS_AND_WORKFLOW: (
        "both",
        BOTH_MESSAGE,
    ),
    status_policy.RejectionReason.STATUS_NOT_FOUND: (
        "invalid_status",
        INVALID_STATUS_MESSAGE,
    ),
    status_policy.RejectionReason.WORKFLOW_NOT_FOUND: (
        "invalid_workflow",
        INVALID_WORKFLOW_MESSAGE,
    ),
    status_policy.RejectionReason.WORKFLOW_HAS_NO_STATUSES: (
        "no_statuses",
        NO_STATUSES_MESSAGE,
    ),
}


def _ref(policy, status: Status):
    return policy.StatusRef(id=status.id, workflow_id=status.workflow_id)


def _workflow_ref(policy, workflow: Workflow):
    return policy.WorkflowRef(
        id=workflow.id,
        project_id=workflow.project_id,
        statuses=tuple(_ref(policy, s) for s in workflow.statuses),
    )


def policy_update_outcome(policy, case: Case) -> Outcome:
    """Resolve rows the way the service's SQL filters would, then decide.

    A status of another workflow or a workflow of another project never reaches
    the policy in production: ``get_workflow_status`` and ``get_workflow`` are
    filtered by the story's workflow/project and raise ``DoesNotExist``. This
    helper reproduces that filtering so both sides of the comparison see the
    same inputs.
    """

    status = (
        STATUSES.get(case.requested_status_id)
        if isinstance(case.requested_status_id, UUID)
        else None
    )
    if status is not None and status.workflow_id != case.story.workflow_id:
        status = None

    workflow = (
        WORKFLOWS.get(case.requested_workflow_id)
        if isinstance(case.requested_workflow_id, UUID)
        else None
    )
    if workflow is not None and workflow.project_id != case.story.project_id:
        workflow = None

    plan = policy.plan_update(
        current_workflow_id=case.story.workflow_id,
        current_status_id=case.story.status_id,
        requested_status_id=case.requested_status_id,
        requested_workflow_id=case.requested_workflow_id,
        resolved_status=_ref(policy, status) if status else None,
        resolved_workflow=_workflow_ref(policy, workflow) if workflow else None,
    )

    if not plan.accepted:
        error, message = REASON_TO_ERROR[plan.rejection]
        return Outcome(error=error, message=message)

    return Outcome(
        workflow_written=plan.workflow_id if plan.workflow_changed else None,
        status_written=plan.status_id if plan.status_changed else None,
        order_target=plan.status_id if plan.status_changed else None,
    )


def policy_create_outcome(policy, case: CreateCase) -> Outcome:
    status = STATUSES.get(case.status_id) if isinstance(case.status_id, UUID) else None
    if status is not None and status.workflow_id != case.workflow_id:
        status = None
    plan = policy.plan_creation(
        workflow_id=case.workflow_id,
        resolved_status=_ref(policy, status) if status else None,
    )
    if not plan.accepted:
        error, message = REASON_TO_ERROR[plan.rejection]
        return Outcome(error=error, message=message)
    # Creation has no workflow move; the order is computed from the validated
    # status, so order_target is comparable but workflow_written is not.
    return Outcome(status_written=plan.status_id, order_target=plan.status_id)


def compare(policy) -> tuple[list[dict], list[dict], int]:
    comparisons: list[dict] = []
    update_rows: list[dict] = []
    failures = 0

    for case in UPDATE_CASES:
        expected = reference_update(case, STATUSES, WORKFLOWS)
        try:
            actual = policy_update_outcome(policy, case)
            raised = None
        except Exception as exc:  # a mutant that crashes is still a detected change
            actual = Outcome(error="exception", message=f"{type(exc).__name__}: {exc}")
            raised = actual.message

        match = actual == expected
        failures += 0 if match else 1
        update_rows.append(
            {
                "case": case.name,
                "request": {
                    "status_id": case.requested_status_id,
                    "workflow_id": case.requested_workflow_id,
                },
                "expected": asdict(expected),
                "actual": asdict(actual),
                "match": match,
                "exception": raised,
            }
        )

    create_rows: list[dict] = []
    for case in CREATE_CASES:
        expected = reference_create(
            workflow_id=case.workflow_id,
            status_id=case.status_id,
            statuses=STATUSES,
        )
        try:
            actual = policy_create_outcome(policy, case)
        except Exception as exc:
            actual = Outcome(error="exception", message=f"{type(exc).__name__}: {exc}")
        match = actual == expected
        failures += 0 if match else 1
        create_rows.append(
            {
                "case": case.name,
                "expected": asdict(expected),
                "actual": asdict(actual),
                "match": match,
            }
        )

    comparisons.append({"update_cases": update_rows})
    comparisons.append({"create_cases": create_rows})
    return comparisons, update_rows + create_rows, failures


# Each mutation is applied to the real source and must be killed by the table.
MUTATIONS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "legacy-sentinel-read-as-none",
        (
            (
                "    if requested_status_id:\n        return RequestShape.EXPLICIT_STATUS",
                "    if requested_status_id is not None:\n        return RequestShape.EXPLICIT_STATUS",
            ),
            (
                "    if requested_workflow_id:\n        return RequestShape.WORKFLOW_CHANGE",
                "    if requested_workflow_id is not None:\n        return RequestShape.WORKFLOW_CHANGE",
            ),
        ),
    ),
    (
        "both-ids-accepted",
        (("        return _reject(RejectionReason.BOTH_STATUS_AND_WORKFLOW)", "        return _accept()"),),
    ),
    (
        "landing-status-is-last",
        (("    landing = resolved_workflow.statuses[0]", "    landing = resolved_workflow.statuses[-1]"),),
    ),
    (
        "workflow-without-statuses-accepted",
        (("    if not resolved_workflow.statuses:", "    if False:"),),
    ),
    (
        "same-workflow-treated-as-change",
        (("    if resolved_workflow.id == current_workflow_id:", "    if False:"),),
    ),
    (
        "same-status-treated-as-change",
        (("        if resolved_status.id == current_status_id:", "        if False:"),),
    ),
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def run_mutants(source: str) -> list[dict]:
    mutant_dir = ARTIFACTS / "mutants"
    mutant_dir.mkdir(parents=True, exist_ok=True)
    # Remove mutants from previous runs so a shrinking list cannot leave stale,
    # misleading evidence behind.
    for stale in mutant_dir.glob("_mutant_*.py"):
        stale.unlink()
    results: list[dict] = []

    for index, (name, replacements) in enumerate(MUTATIONS):
        mutated = source
        applied = True
        for old, new in replacements:
            if mutated.count(old) != 1:
                applied = False
                break
            mutated = mutated.replace(old, new)

        if not applied:
            results.append(
                {
                    "mutant": name,
                    "killed": False,
                    "note": "mutation target not found exactly once; source drifted",
                }
            )
            continue

        module_name = f"_mutant_{index}_{name.replace('-', '_')}"
        path = mutant_dir / f"{module_name}.py"
        path.write_text(mutated, encoding="utf-8")

        spec = importlib.util.spec_from_file_location(module_name, path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        # dataclasses look the module up in sys.modules while decorating, so a
        # spec-only module must be registered before execution.
        sys.modules[module_name] = module
        spec.loader.exec_module(module)

        _, rows, failures = compare(module)
        first = next((r for r in rows if not r["match"]), None)
        results.append(
            {
                "mutant": name,
                "killed": failures > 0,
                "mismatches": failures,
                "first_mismatch": first["case"] if first else None,
                "note": (
                    "detected: " + (first["case"] if first else "")
                    if failures
                    else "SURVIVED: the table cannot see this change"
                ),
            }
        )

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json",
        type=Path,
        default=ARTIFACTS / "status-policy-baseline.json",
        help="where to write the machine-readable report",
    )
    parser.add_argument(
        "--no-mutants",
        action="store_true",
        help="skip the mutation pass (matrix only, faster)",
    )
    args = parser.parse_args()

    comparisons, rows, failures = compare(status_policy)
    mutants = [] if args.no_mutants else run_mutants(POLICY_PATH.read_text("utf-8"))
    surviving = [m for m in mutants if not m["killed"]]

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_commit(),
        "policy_path": str(POLICY_PATH.relative_to(ROOT)),
        "policy_sha256": sha256(POLICY_PATH),
        "reference_path": "validation/reference_status_rules.py",
        "reference_sha256": sha256(ROOT / "validation" / "reference_status_rules.py"),
        "case_count": len(rows),
        "failures": failures,
        "cases": comparisons[0]["update_cases"] + comparisons[1]["create_cases"],
        "mutants": mutants,
        "verdict": "PASS" if failures == 0 and not surviving else "FAIL",
    }
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(
        json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8"
    )

    width = max(len(r["case"]) for r in rows)
    print(f"reference: commit {report['git_commit'][:12]}")
    print(f"{'case'.ljust(width)}  result")
    print("-" * (width + 10))
    for row in rows:
        expected = row["expected"]
        actual = row["actual"]
        print(
            f"{row['case'].ljust(width)}  "
            f"{'ok' if row['match'] else 'MISMATCH'}  "
            f"expected={expected['error'] or 'accepted'} "
            f"actual={actual['error'] or 'accepted'}"
        )

    if mutants:
        print("\nmutants (each must be killed):")
        for mutant in mutants:
            print(
                f"  {mutant['mutant']}: "
                f"{'killed by ' + str(mutant.get('first_mismatch')) if mutant['killed'] else 'SURVIVED'}"
            )

    print(
        f"\n{len(rows) - failures}/{len(rows)} cases match; "
        f"{len(mutants) - len(surviving)}/{len(mutants)} mutants killed"
    )
    print(f"report: {args.json}")
    return 0 if failures == 0 and not surviving else 1


if __name__ == "__main__":
    raise SystemExit(main())
