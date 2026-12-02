#!/usr/bin/env bash
set -euo pipefail
repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
export TENZU_SECRET_KEY=course-test-only-not-production
export TENZU_TOKENS__SIGNING_KEY=course-test-signing-only-not-production
export DJANGO_SETTINGS_MODULE=tests.settings_test
export PYTHONPATH="$repo_dir/src${PYTHONPATH:+:$PYTHONPATH}"
cd "$repo_dir/src"
exec python -m pytest -o addopts='' -n 0 --ds=tests.settings_test "$@"
