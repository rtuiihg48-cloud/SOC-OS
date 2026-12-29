"""Append-only, versioned SQLite knowledge-graph snapshots for local PKE."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterable

from .pke_evidence import VerifiedEvidence, canonical_json


class KnowledgeGraphError(ValueError):
    pass


class VersionedKnowledgeGraph:
    def __init__(self, path: str | Path = "pke_graph.sqlite3"):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS graph_versions (
              graph_id TEXT NOT NULL, version INTEGER NOT NULL,
              nodes_json TEXT NOT NULL, edges_json TEXT NOT NULL,
              provenance_json TEXT NOT NULL, evidence_ids_json TEXT NOT NULL,
              content_hash TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
              PRIMARY KEY(graph_id, version));
            CREATE TRIGGER IF NOT EXISTS graph_versions_no_update BEFORE UPDATE ON graph_versions
              BEGIN SELECT RAISE(ABORT, 'graph versions are immutable'); END;
            CREATE TRIGGER IF NOT EXISTS graph_versions_no_delete BEFORE DELETE ON graph_versions
              BEGIN SELECT RAISE(ABORT, 'graph versions are immutable'); END;
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def append_snapshot(self, graph_id: str, nodes: list[dict[str, Any]],
                        edges: list[dict[str, Any]], provenance: dict[str, Any],
                        verified_evidence: Iterable[VerifiedEvidence]) -> dict[str, Any]:
        if not graph_id or not isinstance(provenance, dict) or not provenance:
            raise KnowledgeGraphError("graph_id and provenance are required")
        if not isinstance(nodes, list) or not nodes or not isinstance(edges, list):
            raise KnowledgeGraphError("nodes must be non-empty and edges must be a list")
        evidence = list(verified_evidence)
        evidence_ids = {e.evidence_id for e in evidence}
        if not evidence_ids:
            raise KnowledgeGraphError("at least one verified evidence record is required")
        node_ids: set[str] = set()
        clean_nodes = []
        for node in nodes:
            if not isinstance(node, dict) or set(node) - {"id", "type", "properties", "evidence_ids"}:
                raise KnowledgeGraphError("node has invalid shape")
            node_id, node_type = node.get("id"), node.get("type")
            if not isinstance(node_id, str) or not node_id or node_id in node_ids:
                raise KnowledgeGraphError("node IDs must be unique non-empty strings")
            if not isinstance(node_type, str) or not node_type:
                raise KnowledgeGraphError("node type is required")
            properties = node.get("properties", {})
            refs = node.get("evidence_ids", [])
            if not isinstance(properties, dict) or not isinstance(refs, list) or not refs:
                raise KnowledgeGraphError("node properties and evidence references are required")
            if any(ref not in evidence_ids for ref in refs):
                raise KnowledgeGraphError("node references unverified or missing evidence")
            node_ids.add(node_id)
            clean_nodes.append({"id": node_id, "type": node_type,
                                "properties": properties, "evidence_ids": sorted(set(refs))})
        clean_edges = []
        for edge in edges:
            if not isinstance(edge, dict) or set(edge) - {"source", "target", "relation", "properties", "evidence_ids"}:
                raise KnowledgeGraphError("edge has invalid shape")
            source, target, relation = edge.get("source"), edge.get("target"), edge.get("relation")
            refs = edge.get("evidence_ids", [])
            if source not in node_ids or target not in node_ids:
                raise KnowledgeGraphError("edge endpoint does not exist in this snapshot")
            if not isinstance(relation, str) or not relation or not isinstance(refs, list) or not refs:
                raise KnowledgeGraphError("edge relation and evidence references are required")
            if any(ref not in evidence_ids for ref in refs):
                raise KnowledgeGraphError("edge references unverified or missing evidence")
            props = edge.get("properties", {})
            if not isinstance(props, dict):
                raise KnowledgeGraphError("edge properties must be an object")
            clean_edges.append({"source": source, "target": target, "relation": relation,
                                "properties": props, "evidence_ids": sorted(set(refs))})
        nodes_json, edges_json = canonical_json(clean_nodes), canonical_json(clean_edges)
        provenance_json, evidence_json = canonical_json(provenance), canonical_json(sorted(evidence_ids))
        digest = hashlib.sha256(canonical_json({"nodes": clean_nodes, "edges": clean_edges,
                                                "provenance": provenance,
                                                "evidence_ids": sorted(evidence_ids)}).encode()).hexdigest()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM graph_versions WHERE graph_id=?",
                                 (graph_id,)).fetchone()[0]
            db.execute("INSERT INTO graph_versions(graph_id,version,nodes_json,edges_json,provenance_json,evidence_ids_json,content_hash) VALUES(?,?,?,?,?,?,?)",
                       (graph_id, version, nodes_json, edges_json, provenance_json, evidence_json, digest))
        return self.get_version(graph_id, int(version))

    def get_version(self, graph_id: str, version: int) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT nodes_json,edges_json,provenance_json,evidence_ids_json,content_hash,created_at FROM graph_versions WHERE graph_id=? AND version=?",
                             (graph_id, version)).fetchone()
        if row is None:
            return None
        material = {"nodes": json.loads(row[0]), "edges": json.loads(row[1]),
                    "provenance": json.loads(row[2]), "evidence_ids": json.loads(row[3])}
        digest = hashlib.sha256(canonical_json(material).encode()).hexdigest()
        if digest != row[4]:
            raise KnowledgeGraphError("graph snapshot content hash mismatch")
        return {"graph_id": graph_id, "version": version, **material,
                "content_hash": row[4], "created_at": row[5]}

    def history(self, graph_id: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            versions = [r[0] for r in db.execute(
                "SELECT version FROM graph_versions WHERE graph_id=? ORDER BY version", (graph_id,))]
        return [self.get_version(graph_id, v) for v in versions]
