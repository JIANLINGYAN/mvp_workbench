"""Stable ids for contract entries and screens.

Without this file, inserting a subject in the middle of the spec renumbers every
later enum value and turns a small feature change into a huge C diff.  The lock
is append-only: names keep their id forever, and removed names become reserved
slots instead of being reused.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .jsonio import read_json, write_json
from .paths import Project

VERSION = 1
BUCKETS = ("subjects", "commands", "events", "screens")


def empty() -> dict[str, Any]:
    return {
        "version": VERSION,
        **{bucket: {} for bucket in BUCKETS},
        "next": {bucket: 0 for bucket in BUCKETS},
    }


def load(project: Project) -> dict[str, Any]:
    path = project.aiui_dir / "ids.json"
    if not path.is_file():
        return empty()
    data = read_json(path, what="id lock")
    base = empty()
    base.update(data)
    for bucket in BUCKETS:
        base.setdefault(bucket, {})
        base.setdefault("next", {})
        base["next"].setdefault(bucket, max(base[bucket].values(), default=-1) + 1)
    return base


def _names(spec: dict[str, Any], bucket: str) -> list[str]:
    if bucket == "screens":
        return [s.get("id") for s in spec.get("screens") or [] if s.get("id")]
    return [x.get("name") for x in spec.get(bucket) or [] if x.get("name")]


def assign(project: Project, spec: dict[str, Any], *, write: bool = True) -> dict[str, Any]:
    lock = load(project)
    for bucket in BUCKETS:
        names = _names(spec, bucket)
        for name in names:
            if name not in lock[bucket]:
                lock[bucket][name] = lock["next"][bucket]
                lock["next"][bucket] += 1
        # Keep removed names in the lock; decorate_contract turns them into
        # reserved slots so later ids never move.
    if write:
        write_json(project.aiui_dir / "ids.json", lock)
    return lock


def decorate_contract(contract: dict[str, Any], spec: dict[str, Any], lock: dict[str, Any]) -> dict[str, Any]:
    for bucket in ("subjects", "commands", "events"):
        active = {x.get("name"): x for x in spec.get(bucket) or []}
        entries: list[dict[str, Any]] = []
        for name, ident in lock.get(bucket, {}).items():
            ident = int(ident)
            if name in active:
                row = dict(active[name])
                row["id"] = ident
            elif bucket == "subjects":
                row = {"name": "", "type": "int", "init": 0, "min": 0, "max": 0,
                       "id": ident, "reserved": True, "removed_name": name}
            elif bucket == "commands":
                row = {"name": "", "arg": "none", "exposed": False, "id": ident,
                       "reserved": True, "removed_name": name}
            else:
                row = {"name": "", "arg": "none", "exposed": False, "id": ident,
                       "reserved": True, "removed_name": name}
            entries.append(row)
        entries.sort(key=lambda x: int(x.get("id", 0)))
        contract[bucket] = entries
    return contract


def contract_entries(contract: dict[str, Any], bucket: str) -> list[dict[str, Any]]:
    return sorted(contract.get(bucket) or [], key=lambda x: int(x.get("id", 0)))
