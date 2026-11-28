"""Briefing store: one JSON file per briefing on the Sprite's persistent
disk, plus an index. A Sprite's filesystem survives sleep/wake and restarts,
so the shelf of briefings is still there tomorrow -- that persistence is the
whole point of running a personal agent on a Sprite instead of a laptop tab.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid


class BriefingStore:
    def __init__(self, data_dir: str | None = None):
        self.dir = data_dir or os.environ.get("SCOUT_DATA_DIR", "data")
        os.makedirs(self.dir, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, briefing_id: str) -> str:
        safe = "".join(c for c in briefing_id if c.isalnum() or c in "-_")
        return os.path.join(self.dir, f"{safe}.json")

    def save(self, question: str, answer: str, sources: list[dict]) -> dict:
        record = {
            "id": uuid.uuid4().hex[:12],
            "question": question,
            "answer": answer,
            "sources": sources,
            "created_at": int(time.time()),
        }
        with self._lock:
            tmp = self._path(record["id"]) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self._path(record["id"]))
        return record

    def get(self, briefing_id: str) -> dict | None:
        path = self._path(briefing_id)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def list(self, limit: int = 50) -> list[dict]:
        out = []
        for name in os.listdir(self.dir):
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                    rec = json.load(f)
            except (OSError, json.JSONDecodeError):
                continue
            out.append({
                "id": rec.get("id"),
                "question": rec.get("question"),
                "created_at": rec.get("created_at"),
                "source_count": len(rec.get("sources") or []),
            })
        out.sort(key=lambda r: r.get("created_at") or 0, reverse=True)
        return out[:limit]
