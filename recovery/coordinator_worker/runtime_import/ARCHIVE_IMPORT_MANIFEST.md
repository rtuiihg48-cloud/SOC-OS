# Archived PKE runtime provenance

Source archive: `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip`

- Archive size: 170,462 bytes.
- Archive SHA-256: `d7b68236e5733036c8de8069eb07900c0d05228194da15855b4ddd8f9b0ca9d0`.
- ZIP integrity: CRC validation passed; 83 archive entries.
- Extracted regular files: 72.
- Per-file SHA-256 manifest: [PKE_RUNTIME_SHA256SUMS.txt](PKE_RUNTIME_SHA256SUMS.txt).
- Verification: a fresh extraction passed `sha256sum -c` for all 72/72 listed files.
- Embedded STEP7 source archive: `baseline_source/PKE_STEP7_SOURCE.zip`.
- Embedded STEP7 archive SHA-256: `20b5926144a8fb24bac363a9cfb3643ae990ac680cac7f093d11baebb2e6af42`.
- Embedded STEP7 hash matches `baseline_source/PKE_STEP7_SOURCE.sha256`.

The per-file manifest paths are relative to the extracted `PKE_PROCESS_BOUNDARY/` directory. The archive and extracted source remain immutable provenance inputs; runtime changes must be applied only to a separate working copy. This manifest does not mean that the archived runtime package has been imported into this Git branch or deployed.

## Import integrity procedure

1. Verify the archive SHA-256 before extraction.
2. Run ZIP CRC validation.
3. Extract into a fresh, dedicated directory.
4. Run `sha256sum -c PKE_RUNTIME_SHA256SUMS.txt` from the extracted `PKE_PROCESS_BOUNDARY/` directory.
5. Preserve `step7_original/` and `baseline_source/PKE_STEP7_SOURCE.zip` unchanged.
6. Apply runtime changes only to a disposable working copy and keep a diff against this manifest baseline.
