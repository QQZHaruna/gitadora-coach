"""把分析结果做成手机看板（单个 HTML 文件）和推送文字。"""

from __future__ import annotations

import json
from pathlib import Path

from .config import GAME_LABELS

TEMPLATE = Path(__file__).with_name("dashboard.html")
SHORT = {"dm": "DM", "gf": "GF"}


def build_site(result: dict, site_dir: Path) -> Path:
    site_dir.mkdir(parents=True, exist_ok=True)
    # "</" 转义后放进 <script> 才安全（曲名里可能有任意字符）
    payload = json.dumps(result, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/", payload)
    out = site_dir / "index.html"
    out.write_text(html, encoding="utf-8")
    (site_dir / "data.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return out


def _signed(value: float | None) -> str:
    return f"{value:+.2f}" if value else ""


def _focus_line(index: int, f: dict) -> str:
    chart = f"{f['diff']}-{f['part']} {f['level']:.2f}"
    if f["kind"] == "not_in_list":
        goal = "通关进表" if f.get("target_ach") is None else f"打到 {f['target_ach']:.2f}% 进表"
    elif f.get("current_ach") is not None:
        goal = f"{f['current_ach']:.2f}% → {f['target_ach']:.2f}%"
    else:
        goal = f"目标 {f['target_ach']:.2f}%"
    return f"{index}. {f['name']}（{chart}）{goal}"


def build_message(result: dict) -> tuple[str, str]:
    """推送标题和正文。正文控制在一屏以内，细节去看板看。"""
    main = result["games"][result["order"][0]]
    # 有的推送渠道（Server酱免费版）卡片上只显示标题，所以把最要紧的信息都放进标题，并控制在 32 字以内
    title = " / ".join(
        f"{SHORT[g]} {result['games'][g]['total']:.2f}"
        + (f"({_signed(result['games'][g]['delta']['total'])})" if result["games"][g]["delta"]["total"] else "")
        for g in result["order"]
    )
    if result.get("stale"):
        title = "抓分失败 · " + title
    else:
        extras = []
        achieved = sum(1 for e in main["events"] if e["outcome"] == "achieved")
        if achieved:
            extras.append(f"课题达成{achieved}")
        if main["delta"]["improved"]:
            extras.append(f"涨分{len(main['delta']['improved'])}张")
        if main["delta"]["new"]:
            extras.append(f"新进表{len(main['delta']['new'])}")
        title += " " + (" ".join(extras) if extras else "无变化")
    lines = []
    if result.get("stale"):
        lines.append(f"⚠ 成绩没有更新：{result['stale']}")
    for gtype in result["order"]:
        game = result["games"][gtype]
        if len(result["order"]) > 1 and not game["focus"]:
            continue
        gap = max(0.0, game["target"] - game["total"])
        lr = game["level_range"]
        lines.append(
            f"【{GAME_LABELS[gtype]}】目标 {game['target']:.0f}，还差 {gap:.2f}；该打的难度 {lr['low']:.1f}~{lr['high']:.1f}"
        )
        for event in game["events"]:
            word = "达成" if event["outcome"] == "achieved" else "轮换"
            lines.append(f"课题{word}：{event['name']}（{event['baseline']:.2f} → {event['final']:.2f}）")
        improved = game["delta"]["improved"]
        if improved:
            best = improved[0]
            more = f" 等 {len(improved)} 张" if len(improved) > 1 else ""
            lines.append(f"涨分：{best['name']} {best['to_skill'] - best['from_skill']:+.2f}{more}")
        if game["focus"]:
            day = max(f["day"] for f in game["focus"])
            lines.append(f"课题曲（最长的已练到第 {day} 天）：")
            lines.extend(_focus_line(i, f) for i, f in enumerate(game["focus"], 1))
        timing = game["plays"]["timing"]
        if timing and timing["verdict"] != "balanced":
            word = "偏早" if timing["verdict"] == "early" else "偏晚"
            lines.append(f"判定整体{word}（FAST {timing['fast']} / SLOW {timing['slow']}），可以调 1 格判定试试")
    coach = (result.get("coach") or {}).get(main["gtype"])
    if coach:
        lines.append("")
        lines.append(coach)
    return title, "\n".join(lines)
