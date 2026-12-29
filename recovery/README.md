# Recovery workspace — META-CUBE / SOC-OS

This branch is a **non-destructive recovery workspace** based on the existing `main` branch. It does not replace or rewrite the original source tree.

## Provenance

- Repository: https://github.com/rtuiihg48-cloud/SOC-OS
- Source branch: `main`
- Source commit: `53c17baae81d8222327979979e6f050b89fee888`
- Source commit date: 2026-09-08T20:47:53Z
- Recovery branch: `recovery/meta-cube-restore-2026-12-29`
- Source inventory: `recovery/source-inventory.json` (full Git tree paths, object IDs and sizes)

The inventory records the exact GitHub tree observed during recovery. It is not a backup of external Replit databases, secrets, deployment state, or uploaded files that were never committed to Git.

## What already exists in the repository

The source tree contains 527 files and 92 directories (619 tree entries), including:
- `artifacts/soc-dashboard`: React operator dashboard
- `artifacts/api-server`: Express control plane, META-CUBE bridge, node exchange, audit and security modules
- `services/meta-cube`: FastAPI execution plane, checkpoint/retry/recovery/DLQ, file and PostgreSQL stores
- `lib/db/migrations` and `services/meta-cube/migrations`: database schema migrations
- `attached_assets`: 33 text assets
- `screenshots`: 11 UI captures
- `docs/superpowers`: architecture and security design documents

## Local restore — Windows 11

Prerequisites: Git, Node.js 24, pnpm, Python 3.12+. PostgreSQL and Redis are optional depending on selected storage/transport mode.

Run the safe clone helper from PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\recovery\restore-windows.ps1
```

Or clone manually:

```powershell
git clone --branch recovery/meta-cube-restore-2026-12-29 --single-branch https://github.com/rtuiihg48-cloud/SOC-OS.git SOC-OS-recovery
cd SOC-OS-recovery
```

Install dependencies only after reviewing the lockfiles and environment requirements:

```powershell
corepack enable
pnpm install --frozen-lockfile
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
py -3.12 -m pip install -e . 
```

## Run tests and services

```powershell
pnpm run typecheck
pnpm run build
cd services/meta-cube
py -3.12 -m pip install -e . 
py -3.12 -m pytest -q
$env:META_CUBE_STORAGE = "file"
$env:PORT = "8008"
py -3.12 main.py
```

For PostgreSQL mode, configure `DATABASE_URL` through a local secret manager/environment variable and inspect/apply the versioned migration deliberately. Do not commit credentials. The service README documents the PostgreSQL startup contract. Redis is supplementary transport, not authoritative persistence.

## Recovery boundaries

- Never commit `.env`, database credentials, API tokens, signing keys, private keys, user data exports, or live database files.
- Do not run database migrations, deployment, or external service changes as part of this restore helper.
- Git contains source and committed assets, not necessarily Replit Postgres rows, Replit Secrets, object storage, deployment configuration, or uncommitted workspace state.
- The Library archive catalog is in `recovery/library-artifact-catalog.json`. Entries marked `catalogued_in_chat_library` are **not yet imported**; their original ZIPs remain unchanged.
- Recovered binary archives will be added under a separate `recovery/library-imports/` path only after hash verification and content/secret review.
- This branch is not production-certified. Passing repository tests does not establish production security or multi-host readiness.

## Current recovery sequence

1. Preserve the original `main` commit.
2. Inventory GitHub source and committed assets.
3. Verify and import Library archives additively.
4. Compare ERA/ASCF and SOC-OS modules; preserve provenance and duplicate versions.
5. Build reproducible local test instructions and verify Windows-compatible paths.
6. Reconcile database schemas and any separately recoverable data exports.
7. Only after validation, prepare a reviewable pull request. Do not merge or deploy automatically.
