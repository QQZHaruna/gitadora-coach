"""把抓到的成绩变成练习建议。

规则来自 note 文章《DrumMania上達論》的做法：
- 目标总 skill ÷ 50 = 每首要打到的平均分；按达成率 80%~95% 反推该打的难度区间。
- 「真正的适正难度」≈ 总 skill ÷ 1000，在这附近把曲子打稳（FC）。
- 课题曲从两类里选：自己比同分段平均低的曲子、大家都收录而自己没有的曲子。
- 每批 2~4 首，最多练一周；没进展就换，约一个月后再回来。
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from .gsv import bracket_of

DIFF_LABEL = {"BAS": "BSC", "ADV": "ADV", "EXT": "EXT", "MAS": "MAS"}
MIN_REF_RATE = 0.10  # 同分段至少 10% 的人收录，才算「大家都在打」
MIN_GAP = 0.5  # 比平均低不到 0.5 分的不提示


def chart_key(r: dict) -> str:
    return f"{r['name']}|{r['part']}|{r['diff']}"


def calc_skill(level: float, achievement: float) -> float:
    """单谱面 skill = 难度 × 达成率 × 20，第 3 位小数起截断（用整数算，避免浮点误差）。"""
    return (round(level * 100) * round(achievement * 100) * 20) // 10000 / 100


def need_achievement(level: float, skill: float) -> float:
    """想拿到指定 skill，这张谱面至少要打到多少达成率（向上取到 0.01%）。"""
    if level <= 0:
        return 0.0
    return math.ceil(skill / (level * 20) * 10000 - 1e-9) / 100


def allowed_greats(notes: int, level: float, target_skill: float) -> int | None:
    """文章里的公式：FC 前提下，为了拿到目标 skill 最多能出几个 GREAT（一个 GREAT 扣 0.5/总物量 的达成率）。"""
    max_skill = level * 20
    if not notes or max_skill <= 0 or target_skill > max_skill:
        return None
    return int((1 - target_skill / max_skill) * 2 * notes)


def resolve_target(total: float, configured: float) -> float:
    """目标 skill：配置了且还没达到就用配置的，否则取下一个 250 分档。"""
    if configured and configured > total:
        return float(configured)
    return float(bracket_of(total) + 250)


def game_day(at: str, day_start_hour: int) -> str:
    """把 'YYYY-MM-DD HH:MM' 归到游戏日（凌晨 N 点前算前一天）。"""
    try:
        dt = datetime.strptime(at, "%Y-%m-%d %H:%M")
    except ValueError:
        return at[:10]
    return (dt - timedelta(hours=day_start_hour)).strftime("%Y-%m-%d")


def _days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _slim(r: dict) -> dict:
    return {k: r[k] for k in ("name", "part", "diff", "level")}


# ---------- 各部分分析 ----------


def compare_with_reference(hot: list[dict], other: list[dict], ref: dict, floors: dict, level_high: float) -> tuple:
    """和同分段玩家对比，得到「低于平均」和「未收录」两张表。"""
    players = ref.get("players") or 0
    if players <= 0:
        return [], []
    min_count = max(3, math.ceil(players * 0.05))
    ref_index = {}
    for pool in ("hot", "other"):
        for r in ref.get(pool, []):
            ref_index[chart_key(r)] = (pool, r)

    below = []
    for pool, records in (("hot", hot), ("other", other)):
        for mine in records:
            hit = ref_index.get(chart_key(mine))
            if not hit or hit[1]["count"] < min_count:
                continue
            avg = hit[1]["avg_skill"]
            gap = round(avg - mine["skill"], 2)
            if gap < MIN_GAP:
                continue
            need = need_achievement(mine["level"], avg)
            below.append(
                {
                    **_slim(mine),
                    "pool": pool,
                    "my_skill": mine["skill"],
                    "my_ach": mine["achievement"],
                    "avg_skill": avg,
                    "gap": gap,
                    "need_ach": need,
                    "ach_delta": round(need - mine["achievement"], 2),
                    "rate": round(hit[1]["count"] / players, 3),
                }
            )
    below.sort(key=lambda x: -x["gap"])

    my_names = {r["name"] for r in hot} | {r["name"] for r in other}
    missing = []
    for pool in ("hot", "other"):
        best_per_song: dict[str, dict] = {}
        for r in ref.get(pool, []):
            if r["name"] in my_names or r["count"] / players < MIN_REF_RATE:
                continue
            if r["name"] not in best_per_song or r["count"] > best_per_song[r["name"]]["count"]:
                best_per_song[r["name"]] = r
        for r in best_per_song.values():
            gain = round(r["avg_skill"] - floors[pool], 2)
            if gain <= 0:
                continue
            missing.append(
                {
                    **_slim(r),
                    "pool": pool,
                    "avg_skill": r["avg_skill"],
                    "rate": round(r["count"] / players, 3),
                    "gain": gain,
                    # 进表需要超过自己这一栏的第 25 名；这一栏没满 25 首时通关就能进
                    "need_enter": need_achievement(r["level"], floors[pool] + 0.01) if floors[pool] > 0 else None,
                    "need_avg": need_achievement(r["level"], r["avg_skill"]),
                    "in_range": r["level"] <= level_high + 0.05,
                }
            )
    missing.sort(key=lambda x: (not x["in_range"], -x["rate"]))
    return below, missing


def polish_candidates(hot: list[dict], other: list[dict], true_level: float) -> list[dict]:
    """适正难度以内、达成率还不到 95% 的收录曲：磨精度就能涨分。"""
    out = []
    for pool, records in (("hot", hot), ("other", other)):
        for r in records:
            if r["achievement"] >= 95 or r["level"] > true_level + 0.3:
                continue
            target_ach = 95.0 if r["achievement"] >= 90 else round(r["achievement"] + 5, 2)
            target_skill = calc_skill(r["level"], target_ach)
            out.append(
                {
                    **_slim(r),
                    "pool": pool,
                    "my_skill": r["skill"],
                    "my_ach": r["achievement"],
                    "target_ach": target_ach,
                    "target_skill": target_skill,
                    "gain": round(target_skill - r["skill"], 2),
                }
            )
    out.sort(key=lambda x: -x["gain"])
    return out


def diff_snapshots(hot: list[dict], other: list[dict], prev_game: dict | None) -> dict:
    """和上一份快照比：哪些谱面涨分了、哪些是新进表的。"""
    if not prev_game:
        return {"improved": [], "new": [], "dropped": []}
    prev = {chart_key(r): r for pool in ("hot", "other") for r in prev_game.get(pool, [])}
    now = {chart_key(r): r for r in hot + other}
    improved, new = [], []
    for key, r in now.items():
        if key in prev:
            if r["skill"] > prev[key]["skill"] + 0.004:
                improved.append(
                    {
                        **_slim(r),
                        "from_skill": prev[key]["skill"],
                        "to_skill": r["skill"],
                        "from_ach": prev[key]["achievement"],
                        "to_ach": r["achievement"],
                    }
                )
        else:
            new.append({**_slim(r), "to_skill": r["skill"], "to_ach": r["achievement"]})
    dropped = [_slim(r) for key, r in prev.items() if key not in now]
    improved.sort(key=lambda x: x["from_skill"] - x["to_skill"])
    return {"improved": improved, "new": new, "dropped": dropped}


def analyze_plays(plays: list[dict], day_start_hour: int) -> dict:
    """游玩记录：最近一个游戏日打了什么，以及判定偏早还是偏晚。"""
    if not plays:
        return {"last_session": None, "timing": None, "count": 0}
    plays = sorted(plays, key=lambda p: p["at"])
    last_day = game_day(plays[-1]["at"], day_start_hour)
    session = [p for p in plays if game_day(p["at"], day_start_hour) == last_day]

    charts: dict[str, dict] = {}
    for p in session:
        c = charts.setdefault(
            chart_key(p), {**_slim(p), "tries": 0, "best_ach": None, "best_skill": None, "notes": p.get("notes")}
        )
        c["tries"] += 1
        ach = p.get("achievement")
        if ach is not None and (c["best_ach"] is None or ach > c["best_ach"]):
            c["best_ach"], c["best_skill"] = ach, p.get("skill")
    totals = {k: sum(p.get(k) or 0 for p in session) for k in ("perfect", "great", "good", "ok", "miss", "notes")}
    notes = totals["notes"] or 0

    recent = plays[-20:]
    fast, slow = sum(p.get("fast") or 0 for p in recent), sum(p.get("slow") or 0 for p in recent)
    timing = None
    if fast + slow >= 200:
        ratio = fast / (fast + slow)
        verdict = "early" if ratio >= 0.65 else "late" if ratio <= 0.35 else "balanced"
        timing = {"fast": fast, "slow": slow, "fast_ratio": round(ratio, 3), "verdict": verdict, "plays": len(recent)}

    return {
        "count": len(plays),
        "last_session": {
            "date": last_day,
            "plays": len(session),
            "first_at": session[0]["at"],
            "last_at": session[-1]["at"],
            "charts": sorted(charts.values(), key=lambda c: -c["tries"]),
            "perfect_rate": round(totals["perfect"] / notes, 4) if notes else None,
            "great_rate": round(totals["great"] / notes, 4) if notes else None,
            "miss_rate": round(totals["miss"] / notes, 4) if notes else None,
        },
        "timing": timing,
    }


# ---------- 课题曲轮换 ----------


def update_plan(
    state: dict,
    today: str,
    my_index: dict[str, dict],
    below: list[dict],
    missing: list[dict],
    polish: list[dict],
    focus_count: int,
    rotate_days: int,
    cooldown_days: int,
) -> tuple[dict, list[dict]]:
    """维护课题曲：达成的、练满一周的移出并进入冷却，再从候选里补满。

    返回 (新状态, 今天发生的事件)。状态结构：{focus: [...], cooldown: {key: 解禁日期}, log: [...]}
    """
    focus = list(state.get("focus", []))
    cooldown = {k: v for k, v in state.get("cooldown", {}).items() if v > today}
    log = list(state.get("log", []))[-200:]
    events = []

    kept = []
    for item in focus:
        mine = my_index.get(item["key"])
        current = mine["skill"] if mine else 0.0
        item["current"] = current
        item["current_ach"] = mine["achievement"] if mine else None
        days = _days_between(item["since"], today)
        if current >= item["target_skill"] - 0.004:
            outcome = "achieved"
        elif days >= rotate_days:
            outcome = "rotated"
        else:
            kept.append(item)
            continue
        event = {
            "date": today,
            "outcome": outcome,
            "key": item["key"],
            "name": item["name"],
            "part": item["part"],
            "diff": item["diff"],
            "level": item["level"],
            "kind": item["kind"],
            "baseline": item.get("baseline", 0.0),
            "final": current,
            "days": days,
        }
        events.append(event)
        log.append(event)
        until = date.fromisoformat(today) + timedelta(days=cooldown_days if outcome == "rotated" else 7)
        cooldown[item["key"]] = until.isoformat()
    focus = kept

    # 候选队列。低于平均：先挑离平均最近的（最快能做到的改进）；未收录：先挑收录率最高、难度在区间内的。
    queue_below = sorted((c for c in below if c["gap"] >= 1.0), key=lambda c: c["ach_delta"])
    queue_missing = [c for c in missing if c["in_range"]]
    queues = {"below_avg": queue_below, "not_in_list": queue_missing, "polish": polish}

    def taken_names() -> set[str]:
        return {i["name"] for i in focus}

    def make_item(kind: str, c: dict) -> dict:
        key = chart_key(c)
        mine = my_index.get(key)
        item = {
            "key": key,
            **_slim(c),
            "pool": c["pool"],
            "kind": kind,
            "since": today,
            "baseline": mine["skill"] if mine else 0.0,
            "baseline_ach": mine["achievement"] if mine else None,
            "current": mine["skill"] if mine else 0.0,
            "current_ach": mine["achievement"] if mine else None,
        }
        if kind == "below_avg":
            item.update(target_skill=c["avg_skill"], target_ach=c["need_ach"], avg_skill=c["avg_skill"])
        elif kind == "not_in_list":
            if c["need_enter"] is None:
                item.update(target_skill=0.01, target_ach=None)
            else:
                item.update(target_skill=calc_skill(c["level"], c["need_enter"]), target_ach=c["need_enter"])
            item.update(avg_skill=c["avg_skill"], rate=c["rate"], avg_ach=c["need_avg"])
        else:
            item.update(target_skill=c["target_skill"], target_ach=c["target_ach"])
        return item

    def pick(kind: str) -> bool:
        for c in queues[kind]:
            key = chart_key(c)
            if key in cooldown or c["name"] in taken_names():
                continue
            focus.append(make_item(kind, c))
            return True
        return False

    while len(focus) < focus_count:
        counts = {k: sum(1 for i in focus if i["kind"] == k) for k in queues}
        # 两类课题曲尽量各占一半，哪类少先补哪类；都没有候选了再用「磨精度」补位
        order = sorted(("below_avg", "not_in_list"), key=lambda k: counts[k]) + ["polish"]
        if not any(pick(kind) for kind in order):
            break

    for item in focus:
        item["day"] = _days_between(item["since"], today) + 1
    return {"focus": focus, "cooldown": cooldown, "log": log}, events


# ---------- 汇总 ----------


def analyze_game(
    gtype: str,
    game: dict,
    ref: dict,
    prev_game: dict | None,
    prev_total: float | None,
    plan_state: dict,
    plays: list[dict],
    official: dict,
    cfg,
    today: str,
) -> tuple[dict, dict]:
    """分析一个机种，返回 (分析结果, 新的课题曲状态)。"""
    hot = sorted(game.get("hot", []), key=lambda r: -r["skill"])
    other = sorted(game.get("other", []), key=lambda r: -r["skill"])
    hot_total = round(sum(r["skill"] for r in hot), 2)
    other_total = round(sum(r["skill"] for r in other), 2)
    computed = round(hot_total + other_total, 2)
    official_skill = official.get("skill")
    total = official_skill if official_skill is not None else computed
    floors = {
        "hot": hot[24]["skill"] if len(hot) >= 25 else 0.0,
        "other": other[24]["skill"] if len(other) >= 25 else 0.0,
    }

    target = resolve_target(total, cfg.targets.get(gtype, 0))
    per_song = target / 50
    level_range = {
        "low": round(per_song / 19, 2),  # 达成率 95% 时需要的难度
        "high": round(per_song / 16, 2),  # 达成率 80% 时需要的难度
        "true": round(total / 1000, 2),
    }

    below, missing = compare_with_reference(hot, other, ref, floors, level_range["high"])
    polish = polish_candidates(hot, other, level_range["true"])
    my_index = {chart_key(r): r for r in hot + other}
    new_plan, _ = update_plan(
        plan_state, today, my_index, below, missing, polish, cfg.focus_count, cfg.rotate_days, cfg.cooldown_days
    )
    # 同一天重复运行时，早先那次产生的「达成 / 轮换」也要继续显示，所以从日志里按日期取
    events = [e for e in new_plan["log"] if e["date"] == today]

    play_info = analyze_plays(plays, cfg.day_start_hour)
    week_ago = (date.fromisoformat(today) - timedelta(days=cfg.rotate_days)).isoformat()
    notes_db = {chart_key(p): p["notes"] for p in plays if p.get("notes")}
    focus_out = []
    for item in new_plan["focus"]:
        mine_plays = [p for p in plays if chart_key(p) == item["key"]]
        recent = [p for p in mine_plays if game_day(p["at"], cfg.day_start_hour) >= week_ago]
        achs = [p["achievement"] for p in recent if p.get("achievement") is not None]
        notes = notes_db.get(item["key"])
        focus_out.append(
            {
                **item,
                "tries_week": len(recent),
                "best_ach_week": max(achs) if achs else None,
                "notes": notes,
                "allowed_greats": allowed_greats(notes, item["level"], item["target_skill"]) if notes else None,
            }
        )

    everything = hot + other
    achs = [r["achievement"] for r in everything]
    levels = [r["level"] for r in everything]
    stats = {
        "avg_level": round(sum(levels) / len(levels), 2) if levels else None,
        "avg_ach": round(sum(achs) / len(achs), 2) if achs else None,
        "min_level": min(levels) if levels else None,
        "max_level": max(levels) if levels else None,
        "lt80": sum(1 for a in achs if a < 80),
        "mid": sum(1 for a in achs if 80 <= a < 95),
        "ge95": sum(1 for a in achs if a >= 95),
    }

    delta = diff_snapshots(hot, other, prev_game)
    delta["total"] = round(total - prev_total, 2) if prev_total is not None else None

    result = {
        "gtype": gtype,
        "total": total,
        "computed_total": computed,
        "official": official,
        "total_matches": official_skill is None or abs(official_skill - computed) < 0.011,
        "hot_total": hot_total,
        "other_total": other_total,
        "floors": floors,
        "bracket": bracket_of(total),
        "target": target,
        "per_song_target": round(per_song, 2),
        "level_range": level_range,
        "ref": {"scope": ref.get("scope"), "players": ref.get("players", 0)},
        "stats": stats,
        "delta": delta,
        "focus": focus_out,
        "events": events,
        "below_avg": below[:12],
        "not_in_list": missing[:20],
        "polish": polish[:8],
        "plays": play_info,
        "hot": hot,
        "other": other,
    }
    return result, new_plan
