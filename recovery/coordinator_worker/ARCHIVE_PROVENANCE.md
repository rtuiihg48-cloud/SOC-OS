# Archived PKE runtime provenance manifest

Review source: `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip`
Archive size: 170,462 bytes
Archive SHA-256: `d7b68236e5733036c8de8069eb07900c0d05228194da15855b4ddd8f9b0ca9d0`
ZIP integrity: CRC check passed (`ZipFile.testzip() == None`)
Archive entries: 83
Extracted regular files: 72

## Source layout observed

- Runtime modules: `pke_runtime/{kernel_worker,data_service,coordinator_client,compat}.py`
- Service/repository modules: `pke_coordinator_service.py`, `pke_data_service.py`, `pke_repository_service.py`, `pke_recovery_coordinator.py`, `pke_secure_graph_writer.py`, `pke_service_bundle.py`, `pke_process_boundary.py`, `pke_ed25519_evidence.py`, `pke_key_registry.py`
- Deployment: kernel launcher, example configs, installer and three systemd units
- Tests: Coordinator, Data Service, Kernel Worker, repository, graph writer, OS deployment, process boundary, key registry and dual-kernel fault suites
- Documentation: progress notes and security/recovery design records
- Original baseline: `baseline_source/PKE_STEP7_SOURCE.zip` plus its checksum manifest and `step7_original/` provenance/checksum records

## STEP7 preservation reference

Embedded STEP7 source archive SHA-256:
`20b5926144a8fb24bac363a9cfb3643ae990ac680cac7f093d11baebb2e6af42`

The source archive checksum was read independently from the extracted archive and matches the adjacent `PKE_STEP7_SOURCE.sha256` manifest. No STEP7 source was edited during this review.

## Review limitations

This manifest records provenance and observed package layout only. It does not mean the archive runtime has been staged into this Git branch, that the IPC patch applies, or that the runtime is deployable. The ZIP was extracted into a disposable review directory; the source archive was not modified. The separate STEP7 source archive is treated as immutable input.

## Next integration procedure

1. Add the reviewed runtime files under a dedicated recovery import/package path; do not overwrite STEP7 originals or existing recovery modules.
2. Verify each staged file against hashes computed from the original archive.
3. Apply the IPC changes to the staged copy only and run `git diff --check`, patch checks and the full targeted test matrix.
4. Add CI that imports and tests the staged runtime package directly.
5. Keep target-host preflight and deployment approval as separate gates.
