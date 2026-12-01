"""gsv.fun 的公开 GraphQL 接口：各分段玩家的「稼ぎ曲」统计，用来做对比基准。

接口按 250 分一档统计（scope=7000 表示 7000~7249 的玩家），每天更新一次，
所以这里按天缓存，一天最多请求一次。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import requests

ENDPOINT = "http://gsv.fun/graphql"
BRACKET = 250

_KASEGI_QUERY = """
query($v: Version, $t: GameType, $s: Int) {
  kasegiNew(version: $v, type: $t, scope: $s) {
    scope count
    hot { name diff part diffValue averageSkill count }
    other { name diff part diffValue averageSkill count }
  }
}"""

_USER_QUERY = """
fragment Half on HalfSkillTable { point data { name part diff skill_value achive_value diff_value } }
query($v: Version, $id: Int) {
  user(version: $v, playerId: $id) {
    playerName
    drumSkill { hot { ...Half } other { ...Half } }
    guitarSkill { hot { ...Half } other { ...Half } }
  }
}"""


def bracket_of(skill: float) -> int:
    return int(skill // BRACKET) * BRACKET


def _post(query: str, variables: dict) -> dict:
    resp = requests.post(
        ENDPOINT,
        json={"query": query, "variables": variables},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=40,
    )
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("errors"):
        raise RuntimeError(f"gsv.fun 返回错误: {payload['errors']}")
    return payload["data"]


def _normalize(raw: dict | None, scope: int) -> dict:
    out = {"scope": scope, "players": 0, "hot": [], "other": []}
    if not raw:
        return out
    out["players"] = raw.get("count") or 0
    for pool in ("hot", "other"):
        for r in raw.get(pool) or []:
            try:
                out[pool].append(
                    {
                        "name": (r["name"] or "").strip(),
                        "part": r["part"],
                        "diff": r["diff"],
                        "level": float(r["diffValue"]),
                        "avg_skill": float(r["averageSkill"]),
                        "count": int(r["count"]),
                    }
                )
            except (KeyError, TypeError, ValueError):
                continue
        out[pool] = _merge_garbled(out[pool])
    return out


def _merge_garbled(records: list[dict]) -> list[dict]:
    """有些人上传时曲名里的特殊字符（①、♥ 等）被存成了 '?'，同一张谱面因此被拆成两条。

    把带 '?' 的记录并回唯一对得上的正常曲名（'?' 当作任意一个字符），人数相加、平均分按人数加权。
    对不上或对上多个的保持原样（曲名本来就带问号的情况）。
    """
    clean = [r for r in records if "?" not in r["name"]]
    result = list(clean)
    for r in records:
        if "?" not in r["name"]:
            continue
        pattern = re.compile("".join("." if ch == "?" else re.escape(ch) for ch in r["name"]))
        matches = [c for c in clean if c["part"] == r["part"] and c["diff"] == r["diff"] and pattern.fullmatch(c["name"])]
        if len(matches) != 1:
            result.append(r)
            continue
        target = matches[0]
        total = target["count"] + r["count"]
        target["avg_skill"] = round((target["avg_skill"] * target["count"] + r["avg_skill"] * r["count"]) / total, 2)
        target["count"] = total
    return result


def fetch_kasegi(version: str, gsv_type: str, scope: int, cache_dir: Path, today: str) -> dict:
    """取某一档的稼ぎ曲统计。网络失败时退回旧缓存；都没有就返回空表（分析会降级）。"""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"kasegi_{version}_{gsv_type}_{scope}.json"
    cached = None
    if cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cached = None
    if cached and cached.get("fetched") == today:
        return cached["data"]
    try:
        raw = _post(_KASEGI_QUERY, {"v": version, "t": gsv_type, "s": scope})["kasegiNew"]
        data = _normalize(raw, scope)
    except (requests.RequestException, RuntimeError, ValueError) as exc:
        print(f"[gsv] 取 {gsv_type} {scope} 档失败: {exc}")
        return cached["data"] if cached else _normalize(None, scope)
    cache_file.write_text(json.dumps({"fetched": today, "data": data}, ensure_ascii=False), encoding="utf-8")
    return data


def fetch_public_user(version: str, player_id: int) -> dict:
    """把 gsv.fun 上公开的某位玩家的技能表转成和 eagate.fetch_snapshot 相同的结构（仅用于演示 / 测试）。"""
    user = _post(_USER_QUERY, {"v": version, "id": player_id})["user"]
    if not user:
        raise RuntimeError(f"gsv.fun 上没有 playerId={player_id}（版本 {version}）")

    def convert(half: dict | None) -> list[dict]:
        records = []
        for r in (half or {}).get("data") or []:
            ach_text = str(r.get("achive_value") or "")
            ach = 100.0 if "MAX" in ach_text.upper() else float(ach_text.replace("%", "") or 0)
            records.append(
                {
                    "name": (r["name"] or "").strip(),
                    "part": r["part"],
                    "diff": r["diff"],
                    "level": float(r["diff_value"]),
                    "achievement": ach,
                    "skill": float(r["skill_value"]),
                }
            )
        return records

    games = {}
    for gtype, key in (("dm", "drumSkill"), ("gf", "guitarSkill")):
        table = user.get(key) or {}
        games[gtype] = {"hot": convert(table.get("hot")), "other": convert(table.get("other"))}
    return {"player_name": "演示玩家", "games": games}
