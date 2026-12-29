# Reproducible tests without Replit

The META-CUBE execution service has a local file-storage mode. Its unit/API/worker
tests are designed to run without Replit, Replit Secrets, Replit PostgreSQL,
Replit Redis, or a deployment URL.

## Python service tests

Requirements are listed explicitly in
`recovery/python-test-requirements.txt`. They are extracted from the
repository's root `pyproject.toml`; the service itself has no separate
`pyproject.toml` or `requirements.txt`.

From the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install --upgrade pip
py -m pip install -r recovery/python-test-requirements.txt
Push-Location services/meta-cube
$env:META_CUBE_STORAGE = "file"
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
py -m pytest -q
Pop-Location
```

Equivalent POSIX commands:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r recovery/python-test-requirements.txt
cd services/meta-cube
META_CUBE_STORAGE=file env -u DATABASE_URL python -m pytest -q
```

The tests use temporary directories and fake Redis streams. The two tests that
exercise a real PostgreSQL instance are guarded by `skipif(not DATABASE_URL)`;
without `DATABASE_URL`, they are skipped. No production database should be
used for test runs. If PostgreSQL integration is later enabled, use a disposable
local test database with the committed migration applied.

## CI

`.github/workflows/meta-cube-recovery-tests.yml` runs the same service test
suite on a clean GitHub-hosted runner for pull requests targeting `main`.
This provides an independent clone/install/test path and does not deploy the
application or contact Replit.

## Scope and limits

- The workflow validates the Python META-CUBE service tests only.
- It does not validate the React dashboard, Express API, complete pnpm
  workspace build, PostgreSQL integration, Redis server integration, Windows
  PowerShell execution, or production deployment.
- A green CI run is evidence of test reproducibility on the runner, not proof
  of production readiness or recovery of Replit databases/secrets/object storage.
