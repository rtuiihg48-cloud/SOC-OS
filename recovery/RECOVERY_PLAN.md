# Recovery plan and completeness ledger

## Source of truth

- Existing GitHub source: `main` at `53c17baae81d8222327979979e6f050b89fee888`.
- Non-destructive working branch: `recovery/meta-cube-restore-2026-12-29`.
- Replit account/project runtime was previously reported suspended/inaccessible. Current Replit data-plane availability is not confirmed.
- ChatGPT Library contains additional ZIP archives and documents. Their presence does not prove that Replit database rows, secrets, object storage, or uncommitted workspace files are recoverable.

## Recovery stages

1. **Git source inventory — recorded.** Full tree manifest committed at `recovery/source-inventory.json`.
2. **Library archive catalog — recorded.** Candidate archive names/sizes and known hashes committed at `recovery/library-artifact-catalog.json`.
3. **Archive byte verification — partial.** Four archives have exact-byte SHA-256 and ZIP integrity records in `recovery/verified-archives.md`.
4. **Binary archive import — pending.** No Library ZIP is claimed as imported into GitHub yet. Preserve original Library copies.
5. **Source reconciliation — pending.** Compare SOC-OS modules with ERA/ASCF/META-CUBE archive versions; retain divergent versions and provenance.
6. **Data recovery — pending.** Inventory database migrations, schemas, and any separately available exports. Never fabricate missing records.
7. **Reproducible local restore — helper committed.** The PowerShell helper only clones into a new, non-existing destination. It does not install packages, run migrations, or deploy.
8. **Validation — pending.** Run Windows 11 tests, API/UI builds, service tests, and DB integration against an isolated local test database.
9. **Review — pending.** Prepare a draft PR after the imported source and test evidence are complete. No automatic merge or deployment.

## Current non-goals

- No change to `main`.
- No deletion, overwrite, or migration of original source files.
- No production deployment.
- No automatic restore into a live database.
- No secrets or live database dumps committed to this public repository.
