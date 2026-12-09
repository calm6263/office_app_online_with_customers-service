#!/bin/sh
# One command for all application checks (used locally and by CI).
# Usage: ci/run_checks.sh [tests|security|all]   (PostgreSQL suites need OFFICE_PG_TEST_URI / OFFICE_PG_RLS_URI)
set -eu
cd "$(dirname "$0")/.."
step=${1:-all}
export OFFICE_LOG_FILE=""
if [ "$step" = tests ] || [ "$step" = all ]; then
    echo "== unit + integration tests (SQLite)"
    python -W ignore -m unittest discover -s tests
    if [ -n "${OFFICE_PG_TEST_URI:-}" ]; then
        echo "== same suite on PostgreSQL"
        OFFICE_DATABASE_URI="$OFFICE_PG_TEST_URI" python -W ignore -m unittest discover -s tests
    fi
    if [ -n "${OFFICE_PG_RLS_URI:-}" ]; then
        echo "== row-level security checks as the restricted app role"
        OFFICE_DATABASE_URI="$OFFICE_PG_RLS_URI" python -W ignore -m unittest tests.rls_check
    fi
fi
if [ "$step" = security ] || [ "$step" = all ]; then
    echo "== bandit (SAST)"
    bandit -q -r office_app_online -x office_app_online/static
    echo "== pip-audit (dependencies)"
    pip-audit -r requirements.txt --progress-spinner off
fi
echo "== all requested checks passed"
