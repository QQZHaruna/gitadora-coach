"""从 e-amusement 抓 GITADORA 的资料、skill 对象曲和最近游玩记录。

只用登录后的 cookie 发普通 HTTP 请求（页面是服务端渲染的 HTML），不需要浏览器。
每次运行每个机种请求 2 个 skill 页 + 最多 4~5 个游玩记录页，再加 1 个资料页，
请求之间间隔 2 秒，对网站的压力和手动翻几页差不多。
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://p.eagate.573.jp/game/gfdm/gitadora_{version}/p/playdata/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
REQUEST_GAP_SECONDS = 2.0
MAX_HISTORY_PAGES = 8  # 网站目前只保留最近 20 次（4 页），留点余量

_FLOAT = re.compile(r"\d+(?:\.\d+)?")
_INT = re.compile(r"\d+")
_PART = re.compile(r"part_([GBD])")
_DIFF = re.compile(r"(BAS|ADV|EXT|MAS)")
_HIST_DIFF = {"bsc": "BAS", "adv": "ADV", "ext": "EXT", "mst": "MAS"}
_HIST_PART = {"dm": "D", "gf": "G", "bass": "B"}
# 资料页表格的行名 -> 输出字段
_PROFILE_ROWS = {
    "Skill": "skill",
    "全曲Skill": "all_skill",
    "最高クリア難度": "max_clear_level",
    "クリア曲数": "clear_count",
    "最高フルコンボ難度": "max_fc_level",
    "フルコンボ曲数": "fc_count",
    "最高エクセレント難度": "max_exc_level",
    "エクセレント曲数": "exc_count",
}


class SessionExpired(Exception):
    """cookie 失效或没登录。"""


class PageStructureError(Exception):
    """登录正常，但页面结构和预期不一致（网站改版了）。"""


def make_session(cookie_header: str) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept-Language": "ja,en;q=0.8",
            "Cookie": cookie_header.strip(),
        }
    )
    return session


def _get(session: requests.Session, url: str, raw_dir: Path | None, raw_name: str) -> tuple[str, BeautifulSoup]:
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    if raw_dir is not None:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / raw_name).write_bytes(resp.content)
    # 传 bytes，让解析器按页面自己声明的编码解码
    return resp.url, BeautifulSoup(resp.content, "html.parser")


def _num(text: str) -> float | None:
    m = _FLOAT.search(text or "")
    return float(m.group()) if m else None


def parse_profile(soup: BeautifulSoup) -> dict:
    """资料页：玩家名 + 官方显示的 GF / DM 各项统计。"""
    name_el = soup.select_one(".profile_name_frame")
    profile = {"player_name": name_el.get_text(strip=True) if name_el else "", "gf": {}, "dm": {}}
    table = soup.select_one("table.play_data")
    if table is None:
        return profile
    for tr in table.select("tbody tr"):
        cells = tr.find_all("td")
        if len(cells) < 3:
            continue
        key = _PROFILE_ROWS.get(cells[0].get_text(strip=True))
        if not key:
            continue
        for gtype, cell in (("gf", cells[1]), ("dm", cells[2])):
            value = _num(cell.get_text())
            if value is not None:
                profile[gtype][key] = value
    return profile


def parse_skill_table(soup: BeautifulSoup) -> list[dict] | None:
    """skill 对象曲列表；页面里找不到表格时返回 None。"""
    table = soup.select_one(".skill_table_tb")
    if table is None:
        return None
    records = []
    for tr in table.find_all("tr"):
        link = tr.select_one("a.text_link")
        skill_cell = tr.select_one("td.skill_cell")
        icons = tr.select("div.music_seq_box > div")
        if link is None or skill_cell is None or len(icons) < 2:
            continue
        part_m = _PART.search(" ".join(icons[0].get("class", [])))
        diff_m = _DIFF.search(" ".join(icons[1].get("class", [])))
        ach_cell, level_cell = tr.select_one("td.achive_cell"), tr.select_one("td.diff_cell")
        ach_text = ach_cell.get_text(strip=True) if ach_cell else ""
        achievement = 100.0 if "MAX" in ach_text.upper() else _num(ach_text)
        skill = _num(skill_cell.get_text())
        level = _num(level_cell.get_text()) if level_cell else None
        if not (part_m and diff_m) or None in (achievement, skill, level):
            continue
        records.append(
            {
                "name": link.get_text().strip(),
                "part": part_m.group(1),
                "diff": diff_m.group(1),
                "level": level,
                "achievement": achievement,
                "skill": skill,
            }
        )
    return records


def parse_stage_results(soup: BeautifulSoup) -> list[dict]:
    """游玩记录页（プレー履歴）：一页 5 条，每条是一次游玩的完整判定明细。"""
    plays = []
    for item in soup.select(".sr_list_tb"):
        date_el, title_el = item.select_one(".play_date"), item.select_one(".title")
        diff_el = item.select_one(".score_data_diff")
        if not (date_el and title_el and diff_el):
            continue
        part = diff = None
        for cls in diff_el.get("class", []):
            prefix, _, suffix = cls.rpartition("_")
            if prefix in _HIST_PART and suffix in _HIST_DIFF:
                part, diff = _HIST_PART[prefix], _HIST_DIFF[suffix]
        if part is None:
            continue
        play = {
            "at": date_el.get_text(strip=True),
            "name": title_el.get_text().strip(),
            "part": part,
            "diff": diff,
            "level": _num(diff_el.get_text()),
        }
        skill_el = item.select_one(".score_skill")
        play["skill"] = _num(skill_el.get_text()) if skill_el else None
        fields = {
            "SCORE": "score", "PERFECT": "perfect", "GREAT": "great", "GOOD": "good", "OK": "ok",
            "MISS": "miss", "MAX COMBO": "max_combo", "FAST": "fast", "SLOW": "slow",
        }
        for tr in item.select("table.sr_data_score_tb tr"):
            title = tr.select_one(".score_title")
            data = tr.select_one(".score_data")
            if not (title and data):
                continue
            label = title.get_text(strip=True)
            if label == "達成率":
                play["achievement"] = _num(data.get_text())
            elif label in fields:
                m = _INT.search(data.get_text())
                play[fields[label]] = int(m.group()) if m else None
        counts = [play.get(k) for k in ("perfect", "great", "good", "ok", "miss")]
        play["notes"] = sum(counts) if all(c is not None for c in counts) else None
        plays.append(play)
    return plays


def fetch_snapshot(
    cookie_header: str,
    version: str,
    game_types: list[str],
    raw_dir: Path | None = None,
    with_history: bool = True,
) -> dict:
    """抓一次完整快照。

    返回 {player_name, profile: {dm: {...}, gf: {...}},
          games: {dm: {hot: [...], other: [...]}, ...}, plays: {dm: [...], ...}}
    """
    if not cookie_header.strip():
        raise SessionExpired("没有配置 EAGATE_COOKIE")
    session = make_session(cookie_header)
    base = BASE.format(version=version)

    url, soup = _get(session, base + "profile.html", raw_dir, "profile.html")
    profile = parse_profile(soup)
    if not profile["player_name"]:
        # 没登录时资料页不会显示玩家名。网站改版也会走到这里，所以提示里两种可能都写上。
        raise SessionExpired(f"资料页里读不到玩家名：登录已失效，或页面改版了（{url}）")

    games: dict[str, dict] = {}
    plays: dict[str, list] = {}
    for gtype in game_types:
        games[gtype] = {}
        for stype, label in ((1, "hot"), (0, "other")):
            time.sleep(REQUEST_GAP_SECONDS)
            url, soup = _get(
                session, f"{base}skill.html?gtype={gtype}&stype={stype}", raw_dir, f"skill_{gtype}_{label}.html"
            )
            records = parse_skill_table(soup)
            if records is None:
                raise PageStructureError(f"skill 页里找不到成绩表（{url}）")
            games[gtype][label] = records[:25]

        plays[gtype] = []
        if with_history:
            for page in range(1, MAX_HISTORY_PAGES + 1):
                time.sleep(REQUEST_GAP_SECONDS)
                _, soup = _get(
                    session,
                    f"{base}stage_result.html?gtype={gtype}&stype=&page={page}",
                    raw_dir,
                    f"stage_{gtype}_{page}.html",
                )
                page_plays = parse_stage_results(soup)
                if not page_plays:
                    break
                plays[gtype].extend(page_plays)
    return {
        "player_name": profile["player_name"],
        "profile": {g: profile[g] for g in game_types},
        "games": games,
        "plays": plays,
    }
