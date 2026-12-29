# Coordinator / PKE runtime integration gap audit — 2026-12-29

## Verified source baseline

Reviewed the user's archived `PKE_WORKING_RUNTIME_INTEGRATION_2026-12-29.zip` (170,462 bytes). ZIP CRC validation passed. The following targeted tests passed in the isolated review environment:

```
python -m pytest -q test_pke_coordinator_service.py test_pke_coordinator_real_integration.py test_pke_recovery_coordinator.py test_pke_data_service.py test_pke_data_service_runtime.py
32 passed in 18.58s
```

The monolithic test discovery attempt hit a pytest module-name collision between the root and nested `test_pke_process_boundary.py`; a separate broad run exceeded the execution time budget. Neither is reported as a product test failure. Full baseline validation remains to be run in bounded groups as documented in the archive.

## Blocking integration defect: Coordinator cannot reach kernel task sockets

The runtime currently has a persistent task socket in `pke_runtime.kernel_worker.serve_tasks`, but:
- it chmods the socket to `0600`;
- it accepts only a peer whose UID equals the worker's own effective UID;
- the kernel systemd units create `/run/pke/kernel-a` and `/run/pke/kernel-b` as private `0700` runtime directories;
- the deployment model assigns Coordinator a distinct UID (61003).

Therefore the separately authenticated Coordinator process cannot traverse the kernel runtime directories or connect to either worker socket. The real integration test proves the Data Service / candidate repository / merge / saga / graph-writer RPC path, but it does not prove Coordinator-to-worker task dispatch through those production sockets.

### Required fix — narrow Coordinator-to-worker IPC

Implement all of the following together; changing only socket mode is insufficient:

1. Create a dedicated `pke-coordinator-clients` group during a reviewed installer update. Coordinator is a member. Kernel worker service identities are members only so their processes can assign the socket group. Do not reuse the broad Data Service client group.
2. Set each kernel unit's `RuntimeDirectoryGroup=pke-coordinator-clients` and `RuntimeDirectoryMode=0750`. Keep each socket in its own kernel-specific directory.
3. Add root-provisioned `coordinator_uid` and `socket_gid` parameters to the worker launch configuration. Validate non-negative integer values and reject UID equality with either kernel identity.
4. Keep the socket owned by its kernel UID, set its group to the dedicated coordinator-client GID, and set mode `0660`.
5. In `SO_PEERCRED`, allow exactly the worker's own UID (health/local self-call if needed) or the configured Coordinator UID. Reject every other UID, even if it is a member of the socket group.
6. Keep the strict request-size bound, duplicate-key rejection, operation-specific task schemas, and response bound. Never permit the Coordinator to choose a kernel identity or access the worker's private key.
7. Add adversarial tests proving: Coordinator UID succeeds; Kernel A cannot call Kernel B; Kernel B cannot call Kernel A; Data Service UID is denied; an unrelated same-group UID is denied; world access is denied; stale-socket replacement is inode/owner checked.
8. Add a dedicated Coordinator systemd unit and installer/preflight checks. It must run as the distinct Coordinator UID and must not receive kernel private-key credentials or direct database paths.

The group provides DAC traversal/connect permission only. `SO_PEERCRED` remains the authoritative caller identity check. MAC enforcement (AppArmor/SELinux) is still a separate deployment gate.

## Additional functional boundary

The current kernel worker signs the supplied candidate content and metadata; it does not independently derive or validate the knowledge claim. The existing README correctly identifies source validation/scoring as missing. The automated lifecycle can orchestrate candidate submission, dual attestation, merge, and saga publication, but it must not be described as autonomous knowledge reasoning until that workload exists.

## Status of this audit

This is a source-backed blocking finding and remediation specification. No socket permissions were weakened, no service was installed or started, and no target host was modified. The existing lifecycle scaffold in this directory remains an additive ingress/journal prototype until the narrow IPC bridge and the real runtime adapter are implemented and tested end-to-end.
