"""Additive Candidate Store facade with atomic idempotency receipts.

Each immutable candidate version and its operation receipt are committed in
one SQLite transaction. The STEP7 source/schema remains untouched.
"""
from __future__ import annotations

import hashlib
import json
import math
from contextlib import closing
from typing import Any

from era_core.persistent_knowledge_evolution import KnowledgeCandidate
from pke_repository_service import (
    RepositoryBoundaryError,
    _expected_attestation,
    _required_text,
)


def _canonical(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    )


def _request_hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


class PKEIdempotentRepositoryFacade:
    """Narrow RPC facade; mutating operations require stable operation IDs."""

    def __init__(self, store, verifier):
        self._store = store
        self._verifier = verifier
        # Additive operational metadata in the SAME database as candidate rows.
        with closing(store._connect()) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS pke_operation_receipts (
                    operation_id TEXT PRIMARY KEY,
                    operation TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS pke_operation_receipts_no_update
                BEFORE UPDATE ON pke_operation_receipts
                BEGIN SELECT RAISE(ABORT,'operation receipts are immutable'); END
            """)
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS pke_operation_receipts_no_delete
                BEFORE DELETE ON pke_operation_receipts
                BEGIN SELECT RAISE(ABORT,'operation receipts are append only'); END
            """)

    def handlers(self):
        return {
            "create_verified_candidate": self.create_verified_candidate,
            "read_candidate": self.read_candidate,
            "merge_verified_candidates": self.merge_verified_candidates,
        }

    @staticmethod
    def _lookup_receipt(db, operation_id, operation, request_hash):
        row = db.execute(
            "SELECT operation, request_hash, response_json "
            "FROM pke_operation_receipts WHERE operation_id=?",
            (operation_id,),
        ).fetchone()
        if row is None:
            return None
        if row[0] != operation or row[1] != request_hash:
            raise RepositoryBoundaryError(
                "operation ID collision: operation or request hash differs"
            )
        return json.loads(row[2])

    def create_verified_candidate(self, payload: dict[str, Any]) -> dict[str, Any]:
        required = {
            "operation_id", "artifact_id", "kernel_id", "contour_id",
            "content", "provenance", "evidence", "confidence", "now",
        }
        if set(payload) - (required | {"contradictions"}) or not required.issubset(payload):
            raise RepositoryBoundaryError("invalid idempotent candidate creation fields")

        operation_id = _required_text(payload["operation_id"], "operation_id")
        artifact_id = _required_text(payload["artifact_id"], "artifact_id")
        kernel_id = _required_text(payload["kernel_id"], "kernel_id")
        contour_id = _required_text(payload["contour_id"], "contour_id")
        content = payload["content"]
        provenance = payload["provenance"]
        evidence = payload["evidence"]
        confidence = payload["confidence"]
        now = payload["now"]
        contradictions = payload.get("contradictions", [])

        if not isinstance(content, dict) or not isinstance(provenance, dict):
            raise RepositoryBoundaryError("content and provenance must be objects")
        if not isinstance(evidence, list) or not evidence or len(evidence) > 64:
            raise RepositoryBoundaryError("evidence must be a non-empty bounded list")
        if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
                or not math.isfinite(confidence) or not 0 <= confidence <= 1):
            raise RepositoryBoundaryError("invalid confidence")
        if isinstance(now, bool) or not isinstance(now, int):
            raise RepositoryBoundaryError("invalid trusted timestamp")
        if (not isinstance(contradictions, list)
                or any(not isinstance(x, str) or len(x) > 512 for x in contradictions)):
            raise RepositoryBoundaryError("invalid contradictions")

        # Workers re-sign an unchanged task with a fresh issued_at after restart.
        # Bind stable signed claims, excluding issued_at/signature from operation identity.
        stable_evidence = []
        for item in evidence:
            if not isinstance(item, dict) or set(item) != {
                "evidence_id", "issuer", "subject_hash", "issued_at", "payload", "signature"
            }:
                raise RepositoryBoundaryError("invalid evidence envelope")
            stable_evidence.append({
                key: item[key] for key in ("evidence_id", "issuer", "subject_hash", "payload")
            })
        semantic_request = {
            key: value for key, value in payload.items()
            if key not in {"operation_id", "now", "evidence"}
        }
        semantic_request["evidence"] = stable_evidence
        request_hash = _request_hash(semantic_request)

        # Receipt lookup, version allocation, candidate insert and receipt insert
        # are serialized by one BEGIN IMMEDIATE transaction.
        with closing(self._store._connect()) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            cached = self._lookup_receipt(
                db, operation_id, "create_verified_candidate", request_hash
            )
            if cached is not None:
                db.commit()
                return cached

            content_json = _canonical(content)
            provenance_json = _canonical(provenance)
            content_hash = hashlib.sha256(content_json.encode("utf-8")).hexdigest()
            verified = [
                self._verifier.verify(item, expected_subject_hash=content_hash, now=now)
                for item in evidence
            ]
            if any(item.issuer != kernel_id for item in verified):
                raise RepositoryBoundaryError("evidence issuer does not match kernel identity")
            for item in verified:
                expected = _expected_attestation(
                    confidence=confidence,
                    provenance=provenance,
                    task_id=item.evidence_id,
                )
                if item.payload != expected:
                    raise RepositoryBoundaryError(
                        "evidence does not bind candidate confidence and provenance"
                    )
            if len({item.evidence_id for item in verified}) != len(verified):
                raise RepositoryBoundaryError("duplicate evidence IDs")

            version = int(db.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 "
                "FROM knowledge_versions WHERE artifact_id=?",
                (artifact_id,),
            ).fetchone()[0])
            db.execute(
                "INSERT INTO knowledge_versions("
                "artifact_id,version,kernel_id,contour_id,content_json,content_hash,"
                "provenance_json,evidence_json,confidence,contradictions_json,merged_from_json"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    artifact_id, version, kernel_id, contour_id, content_json,
                    content_hash, provenance_json, _canonical(evidence),
                    float(confidence), _canonical(contradictions), "[]",
                ),
            )
            result = {
                "artifact_id": artifact_id, "version": version,
                "kernel_id": kernel_id, "contour_id": contour_id,
                "content_hash": content_hash, "confidence": float(confidence),
                "contradictions": list(contradictions),
            }
            db.execute(
                "INSERT INTO pke_operation_receipts("
                "operation_id,operation,request_hash,response_json"
                ") VALUES(?,?,?,?)",
                (
                    operation_id, "create_verified_candidate", request_hash,
                    _canonical(result),
                ),
            )
            db.commit()
            return result

    def read_candidate(self, payload):
        if set(payload) != {"artifact_id", "version"}:
            raise RepositoryBoundaryError("invalid read fields")
        artifact_id, version = payload["artifact_id"], payload["version"]
        record = self._store.get_version(artifact_id, version)
        if record is None:
            raise RepositoryBoundaryError("candidate not found")
        return {
            "artifact_id": artifact_id, "version": version,
            "kernel_id": record["kernel_id"], "contour_id": record["contour_id"],
            "content": record["content"], "content_hash": record["content_hash"],
            "provenance": record["provenance"], "confidence": record["confidence"],
            "contradictions": record["contradictions"],
        }

    def merge_verified_candidates(self, payload: dict[str, Any]) -> dict[str, Any]:
        required = {
            "operation_id", "sources", "merged_kernel_id",
            "contour_id", "min_confidence", "now",
        }
        if set(payload) != required:
            raise RepositoryBoundaryError("invalid idempotent merge fields")
        operation_id = _required_text(payload["operation_id"], "operation_id")
        refs = payload["sources"]
        merged_kernel_id = _required_text(payload["merged_kernel_id"], "merged_kernel_id")
        contour_id = _required_text(payload["contour_id"], "contour_id")
        threshold = payload["min_confidence"]
        now = payload["now"]

        if not isinstance(refs, list) or not 2 <= len(refs) <= 16:
            raise RepositoryBoundaryError("merge requires 2..16 source references")
        if (isinstance(threshold, bool) or not isinstance(threshold, (int, float))
                or not math.isfinite(threshold) or not 0 <= threshold <= 1):
            raise RepositoryBoundaryError("invalid confidence threshold")
        if isinstance(now, bool) or not isinstance(now, int):
            raise RepositoryBoundaryError("invalid trusted timestamp")

        semantic_request = {
            key: value for key, value in payload.items()
            if key not in {"operation_id", "now"}
        }
        request_hash = _request_hash(semantic_request)

        with closing(self._store._connect()) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            cached = self._lookup_receipt(
                db, operation_id, "merge_verified_candidates", request_hash
            )
            if cached is not None:
                db.commit()
                return cached

            authoritative = []
            rows = []
            seen = set()
            for ref in refs:
                if not isinstance(ref, dict) or set(ref) != {"artifact_id", "version"}:
                    raise RepositoryBoundaryError("invalid source reference")
                artifact_id = _required_text(ref["artifact_id"], "artifact_id")
                version = ref["version"]
                if (isinstance(version, bool) or not isinstance(version, int)
                        or version < 1 or (artifact_id, version) in seen):
                    raise RepositoryBoundaryError("invalid or duplicate source version")
                seen.add((artifact_id, version))
                row = db.execute(
                    "SELECT kernel_id,contour_id,content_json,content_hash,"
                    "provenance_json,evidence_json,confidence,contradictions_json "
                    "FROM knowledge_versions WHERE artifact_id=? AND version=?",
                    (artifact_id, version),
                ).fetchone()
                if row is None:
                    raise RepositoryBoundaryError("source candidate not found")
                actual_hash = hashlib.sha256(row[2].encode("utf-8")).hexdigest()
                if actual_hash != row[3]:
                    raise RepositoryBoundaryError("source candidate content hash mismatch")
                evidence = json.loads(row[5])
                provenance = json.loads(row[4])
                contradictions = json.loads(row[7])
                if not evidence:
                    raise RepositoryBoundaryError("source candidate has no evidence")
                verified = [
                    self._verifier.verify(item, expected_subject_hash=row[3], now=now)
                    for item in evidence
                ]
                own_evidence = any(
                    item.issuer == row[0]
                    and item.payload == _expected_attestation(
                        confidence=row[6], provenance=provenance,
                        task_id=item.evidence_id,
                    )
                    for item in verified
                )
                if not own_evidence:
                    raise RepositoryBoundaryError("source evidence binding invalid")
                authoritative.append(KnowledgeCandidate(
                    artifact_id, version, row[0], row[1], row[3],
                    row[6], tuple(contradictions),
                ))
                rows.append(row)

            if (len({item.kernel_id for item in authoritative}) < 2
                    or len({item.artifact_id for item in authoritative}) != 1
                    or len({item.content_hash for item in authoritative}) != 1):
                raise RepositoryBoundaryError(
                    "merge requires independent kernels and matching artifact/content"
                )
            if any(item.confidence < threshold or item.contradictions
                   for item in authoritative):
                raise RepositoryBoundaryError("candidate confidence/contradictions block merge")

            artifact_id = authoritative[0].artifact_id
            version = int(db.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 "
                "FROM knowledge_versions WHERE artifact_id=?",
                (artifact_id,),
            ).fetchone()[0])
            content_json = rows[0][2]
            content_hash = rows[0][3]
            provenance_json = _canonical({
                "merge": "independent-kernel-agreement",
                "sources": [json.loads(row[4]) for row in rows],
            })
            evidence_json = _canonical([
                evidence for row in rows for evidence in json.loads(row[5])
            ])
            confidence = min(float(row[6]) for row in rows)
            merged_from_json = _canonical([
                (item.artifact_id, item.version) for item in authoritative
            ])
            db.execute(
                "INSERT INTO knowledge_versions("
                "artifact_id,version,kernel_id,contour_id,content_json,content_hash,"
                "provenance_json,evidence_json,confidence,contradictions_json,merged_from_json"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    artifact_id, version, merged_kernel_id, contour_id,
                    content_json, content_hash, provenance_json, evidence_json,
                    confidence, "[]", merged_from_json,
                ),
            )
            result = {
                "artifact_id": artifact_id, "version": version,
                "kernel_id": merged_kernel_id, "contour_id": contour_id,
                "content_hash": content_hash, "confidence": confidence,
                "contradictions": [],
            }
            db.execute(
                "INSERT INTO pke_operation_receipts("
                "operation_id,operation,request_hash,response_json"
                ") VALUES(?,?,?,?)",
                (
                    operation_id, "merge_verified_candidates", request_hash,
                    _canonical(result),
                ),
            )
            db.commit()
            return result
