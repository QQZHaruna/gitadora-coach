"""本地数据文件：按游戏日存的快照、历史曲线、课题曲状态。全部是 JSON，云端运行时提交回仓库。"""

from __future__ import annotations

import json
from pathlib import Path


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def save_snapshot(data_dir: Path, date: str, snapshot: dict) -> None:
    save_json(data_dir / "snapshots" / f"{date}.json", snapshot)


def load_snapshot(data_dir: Path, date: str) -> dict | None:
    return load_json(data_dir / "snapshots" / f"{date}.json")


def latest_snapshot(data_dir: Path, before: str | None = None) -> tuple[str, dict] | None:
    """最新的一份快照；给了 before 就只找严格早于那天的。"""
    snap_dir = data_dir / "snapshots"
    if not snap_dir.exists():
        return None
    dates = sorted(p.stem for p in snap_dir.glob("*.json"))
    if before:
        dates = [d for d in dates if d < before]
    for date in reversed(dates):
        snap = load_snapshot(data_dir, date)
        if snap:
            return date, snap
    return None


def update_history(data_dir: Path, date: str, totals: dict[str, float]) -> list[dict]:
    """history.json：每天一行 {date, dm, gf}，同一天重复运行会覆盖。"""
    path = data_dir / "history.json"
    history = [h for h in (load_json(path, []) or []) if h.get("date") != date]
    history.append({"date": date, **totals})
    history.sort(key=lambda h: h["date"])
    save_json(path, history)
    return history
