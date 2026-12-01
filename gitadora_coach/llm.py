"""用 DeepSeek 把分析结果写成一小段教练点评（可选；没配 key 就跳过）。

所有数字都由 analyze.py 算好再交给模型，模型只负责组织语言，不让它自己算分。
同一天、同一份数据只调用一次，结果缓存在 data/cache 里。
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import requests

from .config import GAME_LABELS, ROOT

SYSTEM_PROMPT = """你是 GITADORA（DrumMania / GuitarFreaks）的练习教练。根据给你的 JSON 数据，用简体中文写一段给玩家本人看的点评。

练习原则（来自一篇高手写的上达论，按这些原则给建议）：
- 主力难度应在「总 skill ÷ 1000」附近，把曲子打稳、打出 FC；上限曲（勉强过 80%）和下限曲（轻松 FC）都要练。
- 课题曲每首连打 2~4 次，打完就收工；一周没进展就换曲，不要死磕。
- 上机前先看谱面视频慢放、空挥练手顺，不犹豫了再打。
- 只有当数据里的「判定倾向」写着偏早或偏晚时，才提醒检查判定设置（每次只动 1 格，调好就不要再改）；写着均衡或没有这一项就完全不要提判定。不要说该往哪个方向调。
- 不要只打刷分曲，新曲和喜欢的曲也要打。

写作要求：
- 4~6 句话，不超过 220 个汉字，不要分点、不要标题、不要客套话。
- 只使用 JSON 里出现的数字和曲名，不要自己计算新数字，不要编造曲名或成绩。
- 先说最近一次游玩或成绩变化里最值得注意的一点，再说今天该怎么练课题曲，最后给一条具体可执行的建议。
- 数据里没有的信息（例如没有游玩记录）就不要提。"""


def _find_key() -> str:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key:
        return key
    # 本机开发时顺手复用隔壁 deepseek-agent 项目的 key，只读这一个变量
    sibling = ROOT.parent / "deepseek-agent" / ".env"
    if sibling.exists():
        for line in sibling.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DEEPSEEK_API_KEY="):
                return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def _brief(game: dict) -> dict:
    """只挑点评用得上的字段，控制输入长度。"""
    session = game["plays"]["last_session"]
    timing = game["plays"]["timing"]

    def percent(value: float | None) -> str | None:
        return None if value is None else f"{value * 100:.1f}%"

    return {
        "机种": GAME_LABELS[game["gtype"]],
        "总skill": game["total"],
        "较上次变化": game["delta"]["total"],
        "目标": game["target"],
        "每首平均目标": game["per_song_target"],
        "适正难度区间": [game["level_range"]["low"], game["level_range"]["high"]],
        "打稳区难度": game["level_range"]["true"],
        "收录曲平均难度": game["stats"]["avg_level"],
        "收录曲平均达成率": game["stats"]["avg_ach"],
        "达成率分布": {"低于80": game["stats"]["lt80"], "80到95": game["stats"]["mid"], "95以上": game["stats"]["ge95"]},
        "课题曲": [
            {
                "曲名": f["name"],
                "谱面": f"{f['diff']}-{f['part']} {f['level']}",
                "类型": {"below_avg": "低于同段平均", "not_in_list": "未收录的热门曲", "polish": "磨精度"}[f["kind"]],
                "当前达成率": f.get("current_ach"),
                "目标达成率": f.get("target_ach"),
                "第几天": f["day"],
                "近一周次数": f["tries_week"],
                "近一周最好": f.get("best_ach_week"),
            }
            for f in game["focus"]
        ],
        "最近一次游玩": session
        and {
            "日期": session["date"],
            "次数": session["plays"],
            "PERFECT率": percent(session["perfect_rate"]),
            "MISS率": percent(session["miss_rate"]),
            "打得最多的谱面": [
                {"曲名": c["name"], "谱面": f"{c['diff']}-{c['part']} {c['level']}", "次数": c["tries"], "最好达成率": c["best_ach"]}
                for c in session["charts"][:5]
            ],
        },
        "判定倾向": timing and {"early": "整体偏早", "late": "整体偏晚", "balanced": "均衡"}[timing["verdict"]],
        "涨分的谱面": [
            {"曲名": r["name"], "从": r["from_ach"], "到": r["to_ach"]} for r in game["delta"]["improved"][:5]
        ],
        "今天达成或轮换的课题": [{"曲名": e["name"], "结果": e["outcome"]} for e in game["events"]],
    }


def coach_comment(game: dict, cache_dir: Path, today: str) -> str | None:
    """返回一段点评；没配 key、接口失败时返回 None（不影响其余流程）。"""
    key = _find_key()
    if not key:
        return None
    brief = json.dumps(_brief(game), ensure_ascii=False)
    digest = hashlib.sha256(brief.encode("utf-8")).hexdigest()[:16]
    cache_file = cache_dir / f"coach_{game['gtype']}.json"
    if cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if cached.get("date") == today and cached.get("digest") == digest:
                return cached["text"]
        except (json.JSONDecodeError, KeyError):
            pass

    base = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    body = {
        "model": os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"),
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": brief}],
        "max_tokens": 600,
        "temperature": 0.6,
        "thinking": {"type": "disabled"},
    }
    try:
        resp = requests.post(
            f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=90
        )
        resp.raise_for_status()
        text = (resp.json()["choices"][0]["message"]["content"] or "").strip()
    except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
        print(f"[llm] 点评生成失败: {exc}")
        return None
    if not text:
        return None
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(
        json.dumps({"date": today, "digest": digest, "text": text}, ensure_ascii=False), encoding="utf-8"
    )
    return text
