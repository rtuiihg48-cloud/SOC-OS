from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


class SnapshotStore:
    """Small SQLite snapshot store for a local prototype."""
    def __init__(self, path: str | Path = "citadel_state.sqlite3") -> None:
        self.path = str(path)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
                node_id TEXT NOT NULL, version INTEGER NOT NULL,
                snapshot_json TEXT NOT NULL, PRIMARY KEY(node_id, version))""")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def save(self, snapshot: dict[str, Any]) -> None:
        raw = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
        with self._connect() as db:
            db.execute("INSERT OR REPLACE INTO snapshots(node_id, version, snapshot_json) VALUES (?, ?, ?)",
                       (snapshot["node_id"], int(snapshot["version"]), raw))

    def latest(self, node_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT snapshot_json FROM snapshots WHERE node_id=? ORDER BY version DESC LIMIT 1",
                             (node_id,)).fetchone()
        return json.loads(row[0]) if row else None
