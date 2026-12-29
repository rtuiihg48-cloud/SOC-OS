"""Append-only PKE candidate evolution with evidence-gated Kernel A/B/C merge.

Local SQLite prototype only; this is not distributed consensus or production
identity infrastructure. Use create_verified_candidate and
merge_verified_candidates for security-sensitive flows.
"""
from __future__ import annotations
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import hashlib
import json
import sqlite3

def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

@dataclass(frozen=True)
class KnowledgeCandidate:
    artifact_id: str
    version: int
    kernel_id: str
    contour_id: str
    content_hash: str
    confidence: float
    contradictions: tuple[str, ...]

class PersistentKnowledgeEvolution:
    def __init__(self, path: str | Path = "pke.sqlite3"):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS knowledge_versions (
              artifact_id TEXT NOT NULL, version INTEGER NOT NULL,
              kernel_id TEXT NOT NULL, contour_id TEXT NOT NULL,
              content_json TEXT NOT NULL, content_hash TEXT NOT NULL,
              provenance_json TEXT NOT NULL, evidence_json TEXT NOT NULL,
              confidence REAL NOT NULL, contradictions_json TEXT NOT NULL,
              merged_from_json TEXT NOT NULL,
              created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY(artifact_id, version));
            CREATE INDEX IF NOT EXISTS idx_pke_contour
              ON knowledge_versions(kernel_id, contour_id);
            CREATE TRIGGER IF NOT EXISTS pke_versions_no_update
              BEFORE UPDATE ON knowledge_versions BEGIN
                SELECT RAISE(ABORT, 'knowledge versions are immutable');
              END;
            CREATE TRIGGER IF NOT EXISTS pke_versions_no_delete
              BEFORE DELETE ON knowledge_versions BEGIN
                SELECT RAISE(ABORT, 'knowledge versions are immutable');
              END;
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def _insert(self, artifact_id, kernel_id, contour_id, content, provenance,
                evidence, confidence, contradictions, merged_from=()):
        if not all((artifact_id, kernel_id, contour_id)):
            raise ValueError("artifact_id, kernel_id and contour_id are required")
        if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        if not isinstance(content, dict) or not isinstance(provenance, dict) or not evidence:
            raise ValueError("content/provenance objects and non-empty evidence are required")
        content_json, provenance_json = _canonical(content), _canonical(provenance)
        evidence_json = _canonical(evidence)
        contradictions_json, merged_json = _canonical(list(contradictions)), _canonical(list(merged_from))
        digest = hashlib.sha256(content_json.encode()).hexdigest()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = int(db.execute(
                "SELECT COALESCE(MAX(version),0)+1 FROM knowledge_versions WHERE artifact_id=?",
                (artifact_id,)).fetchone()[0])
            db.execute("""INSERT INTO knowledge_versions
              (artifact_id,version,kernel_id,contour_id,content_json,content_hash,
               provenance_json,evidence_json,confidence,contradictions_json,merged_from_json)
              VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
              (artifact_id, version, kernel_id, contour_id, content_json, digest,
               provenance_json, evidence_json, float(confidence), contradictions_json, merged_json))
        return KnowledgeCandidate(artifact_id, version, kernel_id, contour_id, digest,
                                  float(confidence), tuple(contradictions))

    def create_candidate(self, artifact_id: str, kernel_id: str, contour_id: str,
                         content: dict[str, Any], provenance: dict[str, Any],
                         evidence: list[dict[str, Any]], confidence: float,
                         contradictions: list[str] | None = None) -> KnowledgeCandidate:
        """Legacy migration API; evidence dictionaries are not authenticated here."""
        return self._insert(artifact_id, kernel_id, contour_id, content, provenance,
                            evidence, confidence, contradictions or [])

    def create_verified_candidate(self, artifact_id: str, kernel_id: str, contour_id: str,
                                  content: dict[str, Any], provenance: dict[str, Any],
                                  evidence: list[dict[str, Any]], confidence: float,
                                  verifier, *, now: int | None = None,
                                  contradictions: list[str] | None = None) -> KnowledgeCandidate:
        subject_hash = hashlib.sha256(_canonical(content).encode()).hexdigest()
        if not evidence:
            raise ValueError("verified candidate requires signed evidence")
        verified = [verifier.verify(item, expected_subject_hash=subject_hash, now=now)
                    for item in evidence]
        if len({item.evidence_id for item in verified}) != len(verified):
            raise ValueError("duplicate evidence IDs are not allowed")
        if not any(item.issuer == kernel_id for item in verified):
            raise ValueError("candidate requires evidence signed by its own kernel")
        return self._insert(artifact_id, kernel_id, contour_id, content, provenance,
                            evidence, confidence, contradictions or [])

    def merge_candidates(self, candidates: list[KnowledgeCandidate], *,
                         merged_kernel_id: str, contour_id: str,
                         min_confidence: float = 0.8) -> KnowledgeCandidate:
        """Compatibility merge. Prefer merge_verified_candidates for trusted data."""
        if len(candidates) < 2 or len({c.kernel_id for c in candidates}) < 2:
            raise ValueError("merge requires at least two independent kernels")
        if not 0 <= min_confidence <= 1 or not merged_kernel_id or not contour_id:
            raise ValueError("invalid merge configuration")
        if any(c.confidence < min_confidence or c.contradictions for c in candidates):
            raise ValueError("candidate confidence/contradictions block merge")
        if len({c.content_hash for c in candidates}) != 1 or len({c.artifact_id for c in candidates}) != 1:
            raise ValueError("candidate content/artifact mismatch; merge quarantined")
        refs = [(c.artifact_id, c.version) for c in candidates]
        rows = []
        with closing(self._connect()) as db:
            for aid, ver in refs:
                row = db.execute("""SELECT content_json,content_hash,provenance_json,
                    evidence_json,confidence FROM knowledge_versions
                    WHERE artifact_id=? AND version=?""", (aid, ver)).fetchone()
                if row is None:
                    raise KeyError(f"missing candidate version {aid}:{ver}")
                rows.append(row)
        if any(row[1] != candidates[i].content_hash for i, row in enumerate(rows)):
            raise ValueError("candidate content hash mismatch")
        provenance = {"merge": "independent-kernel-agreement",
                      "sources": [json.loads(r[2]) for r in rows]}
        evidence = [item for r in rows for item in json.loads(r[3])]
        return self._insert(candidates[0].artifact_id, merged_kernel_id, contour_id,
                            json.loads(rows[0][0]), provenance, evidence,
                            min(r[4] for r in rows), [], refs)

    def merge_verified_candidates(self, candidates: list[KnowledgeCandidate], *,
                                  merged_kernel_id: str, contour_id: str, verifier,
                                  min_confidence: float = 0.8,
                                  now: int | None = None) -> KnowledgeCandidate:
        if len(candidates) < 2:
            raise ValueError("verified merge requires at least two candidates")
        for candidate in candidates:
            record = self.get_version(candidate.artifact_id, candidate.version)
            if record is None or record["content_hash"] != candidate.content_hash:
                raise ValueError("candidate record/hash mismatch")
            verified = [verifier.verify(e, expected_subject_hash=candidate.content_hash, now=now)
                        for e in record["evidence"]]
            if not any(e.issuer == candidate.kernel_id for e in verified):
                raise ValueError("candidate lacks evidence signed by its own kernel")
        return self.merge_candidates(candidates, merged_kernel_id=merged_kernel_id,
                                     contour_id=contour_id, min_confidence=min_confidence)

    def get_version(self, artifact_id: str, version: int) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute("""SELECT kernel_id,contour_id,content_json,content_hash,
                provenance_json,evidence_json,confidence,contradictions_json,
                merged_from_json,created_at FROM knowledge_versions
                WHERE artifact_id=? AND version=?""", (artifact_id, version)).fetchone()
        if row is None:
            return None
        if hashlib.sha256(row[2].encode()).hexdigest() != row[3]:
            raise ValueError("knowledge version content hash mismatch")
        return {"artifact_id": artifact_id, "version": version, "kernel_id": row[0],
                "contour_id": row[1], "content": json.loads(row[2]), "content_hash": row[3],
                "provenance": json.loads(row[4]), "evidence": json.loads(row[5]),
                "confidence": row[6], "contradictions": json.loads(row[7]),
                "merged_from": json.loads(row[8]), "created_at": row[9]}

    def history(self, artifact_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            versions = [r[0] for r in db.execute(
                "SELECT version FROM knowledge_versions WHERE artifact_id=? ORDER BY version",
                (artifact_id,)).fetchall()]
        return [self.get_version(artifact_id, v) for v in versions]
