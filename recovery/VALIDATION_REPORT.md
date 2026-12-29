# Recovery branch validation report

Date: 2026-12-29

## Branch integrity and source layout

- Repository: `rtuiihg48-cloud/SOC-OS`
- Recovery ref: `recovery/meta-cube-restore-2026-12-29`
- Observed recovery HEAD before this validation commit:
  `c422dce1ffdf681073b52ece912a4bd81cbdeb9c`
- The ref resolves through the GitHub API and its commit tree is readable.
- The existing source inventory records 619 tree entries (527 files and
  92 directories) from the original source tree.
- The root contains `package.json`, `pnpm-lock.yaml`,
  `pnpm-workspace.yaml`, `.npmrc`, `pyproject.toml`, and `replit.md`.
- META-CUBE service files include `main.py`, the `meta_cube/` package,
  `tests/`, `pytest.ini`, and migrations.

## Clone verification

A direct `git clone --branch recovery/meta-cube-restore-2026-12-29
--single-branch https://github.com/rtuiihg48-cloud/SOC-OS.git` was attempted
from the current execution environment. It failed before Git could contact
GitHub because DNS resolution for `github.com` was unavailable
(`Could not resolve host: github.com`).

Therefore a successful local clone is **not yet verified in this execution
environment**. The branch/ref and tree were independently confirmed through
the GitHub API. The PowerShell clone helper itself refuses to overwrite an
existing destination and verifies the resulting HEAD after clone.

The added GitHub Actions workflow performs checkout on a clean hosted runner;
its result will provide an independent clone and test signal after the draft PR
is opened.

## Replit independence review

The service test files under `services/meta-cube/tests` exercise the service
using temporary file paths, FastAPI's TestClient, and fake Redis stream
adapters. No test imports a Replit SDK or requires a Replit runtime, workspace,
deployment URL, or Replit-specific environment variable.

- File storage is the service's default development mode.
- Redis tests use fake adapters; a running Redis server is not required for
  the default unit suite.
- The two real-PostgreSQL integration tests are explicitly skipped when
  `DATABASE_URL` is absent.
- The PostgreSQL mode is opt-in and requires `META_CUBE_STORAGE=postgres`
  plus `DATABASE_URL`; production startup intentionally fails closed without
  these settings.

The root `pyproject.toml` holds the Python dependency declarations. There is
no service-local `pyproject.toml` or `requirements.txt`; a dedicated,
minimal test requirements file was added under `recovery/` to avoid relying
on Replit's package installer or ambiguous editable-install behavior.

## Test execution status

- Existing archive-level tests previously verified in the separate Library
  imports are not the same as this repository's service test suite.
- The current container has Python 3.13.5, but lacks the declared Redis and
  psycopg modules and cannot resolve package/GitHub hosts. Consequently the
  repository service tests could not be run locally in this session.
- A GitHub Actions workflow was added to install the explicit test dependencies
  and run `pytest -q` from `services/meta-cube` on Python 3.12.
- CI has not yet reported a result at the time this report is written.
- PostgreSQL integration, full pnpm workspace typecheck/build, and Windows
  execution remain unverified.

## Safety boundary

No changes were made to `main`, application source files, database schemas,
original Library archives, Replit settings, deployments, or secrets. The CI
workflow runs tests only; it does not publish artifacts or deploy services.
