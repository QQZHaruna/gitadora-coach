"""一次完整运行：抓取 → 存档 → 分析 → 生成看板 → 推送。"""

from __future__ import annotations

import os

from . import analyze, eagate, gsv, llm, notify, report, store
from .config import GSV_TYPE, Config

MIN_REF_PLAYERS = 15


def _merge_plays(data_dir, new_plays: dict[str, list]) -> dict[str, list]:
    """把这次抓到的游玩记录并进 plays.json（网站只留最近 20 次，所以要自己累积）。"""
    path = data_dir / "plays.json"
    stored = store.load_json(path, {}) or {}
    for gtype, plays in new_plays.items():
        merged = {(p["at"], p["name"], p["part"], p["diff"]): p for p in stored.get(gtype, [])}
        for p in plays:
            merged[(p["at"], p["name"], p["part"], p["diff"])] = p
        stored[gtype] = sorted(merged.values(), key=lambda p: p["at"])[-3000:]
    store.save_json(path, stored)
    return stored


def _game_total(snapshot: dict, gtype: str) -> float | None:
    official = (snapshot.get("profile") or {}).get(gtype, {}).get("skill")
    if official is not None:
        return official
    game = snapshot.get("games", {}).get(gtype)
    if not game:
        return None
    return round(sum(r["skill"] for pool in ("hot", "other") for r in game.get(pool, [])), 2)


def _reference(cfg: Config, gtype: str, total: float, target: float, today: str) -> dict:
    """对比基准：优先用目标所在分段的玩家；人太少就退回自己所在的分段。"""
    cache = cfg.data_dir / "cache"
    ref = gsv.fetch_kasegi(cfg.version, GSV_TYPE[gtype], gsv.bracket_of(target), cache, today)
    if ref["players"] < MIN_REF_PLAYERS and gsv.bracket_of(total) != ref["scope"]:
        own = gsv.fetch_kasegi(cfg.version, GSV_TYPE[gtype], gsv.bracket_of(total), cache, today)
        if own["players"] > ref["players"]:
            ref = own
    return ref


def build_result(cfg: Config, snapshot: dict, today: str, stale: str = "", use_llm: bool = True) -> dict:
    """snapshot 是刚抓到的（或上一次存下来的）数据；返回看板用的完整结果，并更新 data/ 下的状态文件。"""
    data_dir = cfg.data_dir
    plays = _merge_plays(data_dir, snapshot.get("plays") or {})
    previous = store.latest_snapshot(data_dir, before=today)
    prev_snap = previous[1] if previous else None
    plan = store.load_json(data_dir / "plan.json", {}) or {}

    games, totals = {}, {}
    for gtype in cfg.game_types:
        game = snapshot["games"].get(gtype)
        if not game or not (game.get("hot") or game.get("other")):
            continue
        official = (snapshot.get("profile") or {}).get(gtype, {})
        total = _game_total(snapshot, gtype)
        target = analyze.resolve_target(total, cfg.targets.get(gtype, 0))
        ref = _reference(cfg, gtype, total, target, today)
        result, plan[gtype] = analyze.analyze_game(
            gtype=gtype,
            game=game,
            ref=ref,
            prev_game=prev_snap["games"].get(gtype) if prev_snap else None,
            prev_total=_game_total(prev_snap, gtype) if prev_snap else None,
            plan_state=plan.get(gtype, {}),
            plays=plays.get(gtype, []),
            official=official,
            cfg=cfg,
            today=today,
        )
        result["delta"]["since"] = previous[0] if previous else None
        games[gtype] = result
        totals[gtype] = result["total"]

    if not stale:
        store.save_snapshot(
            data_dir,
            today,
            {
                "date": today,
                "fetched_at": cfg.now().strftime("%Y-%m-%d %H:%M"),
                "player_name": snapshot["player_name"],
                "profile": snapshot.get("profile", {}),
                "games": snapshot["games"],
            },
        )
        history = store.update_history(data_dir, today, totals)
    else:
        history = store.load_json(data_dir / "history.json", []) or []
    store.save_json(data_dir / "plan.json", plan)

    coach = {}
    if use_llm:
        for gtype, game in games.items():
            text = llm.coach_comment(game, data_dir / "cache", today)
            if text:
                coach[gtype] = text

    return {
        "generated_at": cfg.now().strftime("%Y-%m-%d %H:%M"),
        "date": today,
        "player_name": snapshot["player_name"],
        "version": cfg.version,
        "stale": stale,
        "order": sorted(games, key=lambda g: -games[g]["total"]),
        "games": games,
        "history": history,
        "coach": coach,
        "config": {
            "rotate_days": cfg.rotate_days,
            "focus_count": cfg.focus_count,
            "github_repo": cfg.github_repo,
            "github_branch": os.environ.get("GITHUB_REF_NAME", "main"),
        },
    }


def run(cfg: Config, push: bool = True, use_llm: bool = True, save_raw: bool = False, snapshot: dict | None = None) -> int:
    """返回进程退出码。snapshot 不为空时跳过抓取（演示 / 测试用）。"""
    today = cfg.today()
    stale = ""
    if snapshot is None:
        try:
            snapshot = eagate.fetch_snapshot(
                os.environ.get("EAGATE_COOKIE", ""),
                cfg.version,
                cfg.game_types,
                raw_dir=cfg.data_dir / "raw" if save_raw else None,
            )
        except eagate.SessionExpired as exc:
            stale = str(exc)
        except eagate.PageStructureError as exc:
            stale = f"页面结构变了，需要更新解析代码（{exc}）"
        if stale:
            print(f"[eagate] {stale}")
            previous = store.latest_snapshot(cfg.data_dir)
            if previous is None:
                if push:
                    notify.send("GITADORA 抓分失败", stale + "\n需要重新登录并更新 EAGATE_COOKIE。", cfg.dashboard_url)
                return 2
            snapshot = {**previous[1], "plays": {}}

    result = build_result(cfg, snapshot, today, stale=stale, use_llm=use_llm)
    if not result["games"]:
        print("没有任何机种的成绩数据。")
        return 3
    out = report.build_site(result, cfg.site_dir)
    title, body = report.build_message(result)
    for gtype in result["order"]:
        game = result["games"][gtype]
        if game["official"].get("skill") is None:
            check = "没有资料页数据，无法核对"
        elif game["total_matches"]:
            check = "一致"
        else:
            check = f"不一致（按技能表算出 {game['computed_total']:.2f}）"
        print(f"[{gtype}] skill {game['total']:.2f}，与资料页核对：{check}；课题曲 {len(game['focus'])} 首")
    print(f"看板已生成：{out}")
    if push:
        sent = notify.send(title, body, cfg.dashboard_url)
        if sent:
            print(f"已推送：{', '.join(sent)}")
    else:
        print(f"\n{title}\n{body}")
    return 0
