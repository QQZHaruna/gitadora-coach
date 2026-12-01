"""全量分表：每张打过的谱面一条记录，存在 data/scores.json。

三个来源往里写：
- 全量同步（曲別成績详情页）：最权威，带游玩次数；大约每月跑一次。
- skill 对象曲（每次抓分都有）：这 50 张的达成率一定是最新的。
- 最近游玩记录（每次抓分都有）：刷新了纪录就更新，并累计游玩次数。

结构：{gtype: {"full_synced_at": "YYYY-MM-DD HH:MM" | None, "listed": 曲目总数, "pending": 还没抓的曲数,
              "songs": {曲名: {"date": 同步日期, "ranks": 同步时列表页上各难度的评级图标}},
              "charts": {"曲名|part|diff": {...}}}}
"""

from __future__ import annotations

from pathlib import Path

from . import store
from .analyze import calc_skill, chart_key

FILE = "scores.json"


def load(data_dir: Path) -> dict:
    return store.load_json(data_dir / FILE, {}) or {}


def save(data_dir: Path, scores: dict) -> None:
    store.save_json(data_dir / FILE, scores)


def game(scores: dict, gtype: str) -> dict:
    return scores.setdefault(gtype, {"full_synced_at": None, "listed": 0, "songs": {}, "charts": {}})


def _chart(game_scores: dict, name: str, part: str, diff: str) -> dict:
    key = chart_key({"name": name, "part": part, "diff": diff})
    return game_scores["charts"].setdefault(
        key,
        {
            "name": name, "part": part, "diff": diff, "level": None, "achievement": None, "skill": None,
            "play_count": 0, "clear_count": 0, "rank": None, "score": None, "max_combo": None,
            "source": "", "counted_until": "", "last_played": None,
        },
    )


def _set_best(chart: dict, level: float | None, achievement: float | None, skill: float | None, source: str) -> None:
    if level:
        chart["level"] = level
    if achievement is None:
        return
    if chart["achievement"] is None or achievement > chart["achievement"]:
        chart["achievement"] = achievement
        chart["skill"] = skill if skill is not None else calc_skill(chart["level"] or 0, achievement)
        chart["source"] = source
    elif chart["level"]:  # 难度值改过的话，按现在的难度值重算
        chart["skill"] = calc_skill(chart["level"], chart["achievement"])


def apply_detail(game_scores: dict, name: str, charts: list[dict], now: str) -> None:
    """全量同步抓到的一首歌。游玩次数以官方为准，并记下同步时刻，之后的游玩才往上累加。"""
    for c in charts:
        if not c.get("play_count") and c.get("achievement") is None:
            continue  # 这个难度没打过
        chart = _chart(game_scores, name, c["part"], c["diff"])
        chart["level"] = c["level"] or chart["level"]
        if c.get("achievement") is not None:
            chart["achievement"] = c["achievement"]
            chart["skill"] = calc_skill(chart["level"] or 0, c["achievement"])
            chart["source"] = "full"
        chart.update(
            play_count=c.get("play_count", 0), clear_count=c.get("clear_count", 0), rank=c.get("rank"),
            score=c.get("score"), max_combo=c.get("max_combo"), counted_until=now,
        )


def apply_skill_table(game_scores: dict, records: list[dict]) -> None:
    for r in records:
        chart = _chart(game_scores, r["name"], r["part"], r["diff"])
        _set_best(chart, r["level"], r["achievement"], r["skill"], "skill")


def apply_plays(game_scores: dict, plays: list[dict]) -> None:
    """按时间顺序吃进游玩记录：比 counted_until 新的才算一次新的游玩。"""
    for p in sorted(plays, key=lambda x: x["at"]):
        chart = _chart(game_scores, p["name"], p["part"], p["diff"])
        if p["at"] > chart["counted_until"]:
            chart["play_count"] += 1
            chart["counted_until"] = p["at"]
        if not chart["last_played"] or p["at"] > chart["last_played"]:
            chart["last_played"] = p["at"]
        _set_best(chart, p.get("level"), p.get("achievement"), p.get("skill"), "play")


def select_songs_to_sync(played: list[dict], synced: dict, today: str, force: bool = False) -> list[dict]:
    """从列表页扫到的「有评级图标的曲子」里，挑出这次需要打开详情页的。

    没同步过的、列表页上评级图标和上次同步时不一样的，需要抓。force 时除了今天已抓过的全部重抓。
    顺带把旧格式的记录（只有日期）补上当前的评级图标作为基准。
    """
    todo = []
    for song in played:
        record = synced.get(song["name"])
        if isinstance(record, str):  # 旧格式只记了日期
            record = synced[song["name"]] = {"date": record, "ranks": None}
        if record is None:
            todo.append(song)
        elif force and record["date"] != today:
            todo.append(song)
        elif record["ranks"] is None:
            record["ranks"] = song["ranks"]
        elif record["ranks"] != song["ranks"]:
            todo.append(song)
    return todo


def summary(game_scores: dict) -> dict:
    charts = game_scores.get("charts", {})
    return {
        "full_synced_at": game_scores.get("full_synced_at"),
        "charts": sum(1 for c in charts.values() if c["achievement"] is not None),
        "songs": len({c["name"] for c in charts.values() if c["achievement"] is not None}),
        "listed": game_scores.get("listed", 0),
        "synced_songs": len(game_scores.get("songs", {})),
        "pending": game_scores.get("pending"),
    }
