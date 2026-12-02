## Problem and result

The social signup endpoint mixed allauth session orchestration with redirect-query parsing and output-schema selection. This change moves only the response translation into `auth.services.serialize_social_signup_response`; existing HTTP behavior, schemas, session side effects, and error mapping remain unchanged.

Course work for Novaxplr, assisted by Codex. Upstream source: BIRU-Scop/tenzu-back at `97e8d271e4787b156a30fd674a5b1052c57a1d7e`. This PR is intended for the student's fork, with `main` as its base.

## Traceability

- `contract:social-signup-response`: preserve parsing defaults, first nonblank repeated value, access-key precedence, schema validation and exact JSON.
- `contract:auth-config`: preserve provider order, field whitelist, aliases and nulls; adjacent regression tests only.
- `component:auth-api`, `component:auth-service`: API retains session/signup side effects; service owns translation.
- `repo:rule-auth-dependency`, `repo:rule-no-schema-orm-expansion`: do not add ORM-backed JWT schema imports to `auth.serializers`.
- All six `invariant:*` rules are frozen; no teacher approval for relaxation was requested or required because none were relaxed.

## REFACTOR-SCOPE verification

1. **Test before refactor:** commit `7b64738e95ee4142b884acc1396a5a87bd381d6b` contains characterization tests while production auth files still match upstream. Refactor commit: `c7d9e733ba7a35af03022a1abec785d254910650`.
2. **Same tests before/after:** 41 passed in each run. Test file SHA-256 and protected invariant YAML SHA-256 remain identical; see `course/records/baseline-manifest.json` and `24-mechanical-review.log`.
3. **Exact behavior:** 22 captured in-process Django Ninja HTTP responses match by status and full JSON; zero differences in `18-response-equivalence.log`.
4. **Coverage:** `auth/serializers.py` 100%; complete auth package 31%. This is scoped evidence, not full-module coverage. Extracted helper statements and both selection branches are covered.
5. **Counterexamples:** two deliberate faults in temporary copies pass weak assertions and fail strong contracts. See `21-controlled-counterexamples.log`; these are controlled fault-injection experiments, not an invented team incident.
6. **Review:** AST comparison confirms the API side-effect prefix and moved parsing/selection logic are unchanged. Exactly two production files differ. Review is by the same Codex agent; independent human review remains pending.
7. **Structured docs:** 15 canonical YAML artifacts pass offline JSON Schema, references, source paths and frozen-invariant checks with explicit warnings; `25-final-yaml-audit.log`.

## Limitations

- Full official Docker stack is not running. The existing PostgreSQL-backed `test_auth_config` errors during DB setup (`12-existing-auth-baseline.log`); no claim of database/live OAuth integration success.
- `pi-agent-codebase-workflows@0.6.1` is installed. Pi CLI stops because no model credentials are configured. Installed templates were loaded and followed by Codex in the current Work session; this is not represented as a successful Pi CLI LLM run.
- Core lint and production import checks pass. Broader lint attempts and a frozen test import grouping warning are retained in the logs.
- Team members remain blank. No human approval, four-week timeline, or student personal experience is fabricated.

## Reproduce

Use Python 3.14 and `buildrun/docker/tenzu/requirements/devel.txt`, plus `course/requirements-tools.txt`. Run the commands in `course/README.md`. Live integration checks need PostgreSQL and the relevant services. No database migrations or public API changes are included.
