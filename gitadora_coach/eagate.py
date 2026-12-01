"""从 e-amusement 抓 GITADORA 的资料、skill 对象曲和最近游玩记录。

只用登录后的 cookie 发普通 HTTP 请求（页面是服务端渲染的 HTML），不需要浏览器。
每次运行每个机种请求 2 个 skill 页 + 最多 4~5 个游玩记录页，再加 1 个资料页，
请求之间间隔 2 秒，对网站的压力和手动翻几页差不多。
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE = "https://p.eagate.573.jp/game/gfdm/gitadora_{version}/p/playdata/"
COOKIE_DOMAIN = "p.eagate.573.jp"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
REQUEST_GAP_SECONDS = 2.0
MAX_HISTORY_PAGES = 8  # 网站目前只保留最近 20 次（4 页），留点余量
CATEGORY_COUNT = 37  # 曲別成績按曲名分的类别数：数字・記号、A~Z、あ行~わ行
FULL_SYNC_GAP_SECONDS = 6.0  # 全量同步时每个详情页之间的间隔
FULL_SYNC_REST_EVERY = 50  # 每抓这么多个详情页，额外歇一会儿
FULL_SYNC_REST_SECONDS = 30.0
FULL_SYNC_RETRY_WAIT_SECONDS = 60.0  # 详情页异常时等这么久再试一次，只试一次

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
    """登录 cookie 要放进 cookie jar，不能直接写成 Cookie 请求头。

    requests 只要 jar 里有任何 cookie，就会用 jar 的内容覆盖手写的 Cookie 头。
    网站在连续访问十几分钟后会下发别的 cookie，手写的登录 cookie 就被顶掉、变成未登录
    （全量同步两次都断在第 16~17 分钟，就是这个原因）。
    """
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "ja,en;q=0.8"})
    for part in cookie_header.split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name:
            session.cookies.set(name, value, domain=COOKIE_DOMAIN, path="/")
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


# ---------- 全量分表（曲別成績） ----------


def parse_music_list(soup: BeautifulSoup) -> list[dict] | None:
    """曲別成績的一个类别页：每首歌的名字、详情页链接、各难度的评级图标。找不到表格时返回 None。"""
    table = soup.select_one("table.music_table_tb")
    if table is None:
        return None
    songs = []
    for tr in table.select("tbody tr"):
        link = tr.select_one("a.text_link")
        if link is None:
            continue
        ranks = []
        for td in tr.select("td.score_data_rank"):
            rank = None
            for cls in td.get("class", []):
                if cls.startswith("icon") and cls[4:] not in ("", "-"):
                    rank = cls[4:]
            ranks.append(rank)
        songs.append({"name": link.get_text().strip(), "href": link.get("href", ""), "ranks": ranks})
    return songs


def parse_music_detail(soup: BeautifulSoup, default_part: str) -> list[dict]:
    """一首歌的详情页：每个难度一张表，含难度值、游玩次数、达成率等。没打过的难度达成率为 None。"""
    labels = {
        "プレー回数": "play_count", "クリア回数": "clear_count", "達成率": "achievement",
        "ハイスコア": "score", "MAX COMBO": "max_combo",
    }
    charts = []
    for table in soup.select("table.music_detail"):
        head = table.select_one("thead th")
        diff_m = _DIFF.search(" ".join(head.get("class", []))) if head else None
        if not diff_m:
            continue
        # GF 的页面里吉他和贝斯各有一组表，靠表格前面的 md_part_* 区分（DM 没有后缀）
        part = default_part
        marker = table.find_previous(class_=re.compile(r"^md_part_"))
        if marker is not None:
            suffix = next((c[8:] for c in marker.get("class", []) if c.startswith("md_part_")), "")
            if suffix[:1].upper() in ("G", "B", "D"):
                part = suffix[:1].upper()
        chart = {"part": part, "diff": diff_m.group(1), "level": _num(head.get_text()), "rank": None, "clear": ""}
        for tr in table.select("tbody tr"):
            cells = tr.find_all("td")
            if len(cells) < 2:
                continue
            label = cells[0].get_text(strip=True)
            if label == "最高ランク":
                for cell in cells[1:]:
                    classes = cell.get("class", [])
                    extra = [c for c in classes if c not in ("r", "score_data_rank", "score_data_clear", "none")]
                    if "score_data_rank" in classes and extra:
                        chart["rank"] = extra[0]
                    elif "score_data_clear" in classes and extra:
                        chart["clear"] = extra[0]
            elif label in labels:
                text = cells[1].get_text(strip=True)
                if labels[label] == "achievement":
                    chart["achievement"] = _num(text)
                else:
                    m = _INT.search(text)
                    chart[labels[label]] = int(m.group()) if m else 0
        chart.setdefault("achievement", None)
        charts.append(chart)
    return charts


def fetch_full_scores(
    cookie_header: str,
    version: str,
    gtype: str,
    on_song,
    skip_names: frozenset[str] = frozenset(),
    limit: int | None = None,
    log=print,
) -> dict:
    """全量同步：先扫 37 个类别页，再逐个打开「有评级图标」的歌的详情页。

    每抓完一首就调用 on_song(歌名, 谱面列表)，由调用方落盘，所以中途出错也不会白抓。
    遇到任何异常（HTTP 错误、页面不对）立刻停下并抛出，不重试。
    """
    if not cookie_header.strip():
        raise SessionExpired("没有配置 EAGATE_COOKIE")
    session = make_session(cookie_header)
    base = BASE.format(version=version)
    default_part = {"dm": "D", "gf": "G"}[gtype]

    _, soup = _get(session, base + "profile.html", None, "")
    if not parse_profile(soup)["player_name"]:
        raise SessionExpired("资料页里读不到玩家名：登录已失效，或页面改版了")

    songs = []
    for cat in range(CATEGORY_COUNT):
        time.sleep(REQUEST_GAP_SECONDS)
        url, soup = _get(session, f"{base}music.html?gtype={gtype}&cat={cat}", None, "")
        page = parse_music_list(soup)
        if page is None:
            raise PageStructureError(f"曲別成績页里找不到曲目表（{url}）")
        songs.extend(page)
    played = [s for s in songs if any(s["ranks"])]
    todo = [s for s in played if s["name"] not in skip_names]
    if limit is not None:
        todo = todo[:limit]
    log(f"[full] 共 {len(songs)} 首，有成绩的 {len(played)} 首，本次要抓 {len(todo)} 首")

    for i, song in enumerate(todo):
        time.sleep(FULL_SYNC_GAP_SECONDS)
        if i and i % FULL_SYNC_REST_EVERY == 0:
            log(f"[full] 已抓 {i}/{len(todo)}，歇 {FULL_SYNC_REST_SECONDS:.0f} 秒")
            time.sleep(FULL_SYNC_REST_SECONDS)
        url, soup = _get(session, urljoin(base, song["href"]), None, "")
        charts = parse_music_detail(soup, default_part)
        if not charts:
            # 实测偶尔会有一页临时拿不到内容，过一会儿就好。等一分钟再试一次，还不行就停，不反复重试。
            said = " ".join(soup.get_text(" ", strip=True).split())[:120]
            log(f"[full] 「{song['name']}」的详情页没有成绩表（页面内容：{said}）。{FULL_SYNC_RETRY_WAIT_SECONDS:.0f} 秒后再试一次")
            time.sleep(FULL_SYNC_RETRY_WAIT_SECONDS)
            url, soup = _get(session, urljoin(base, song["href"]), None, "")
            charts = parse_music_detail(soup, default_part)
        if not charts:
            raise PageStructureError(f"详情页里找不到成绩表：登录中途失效，或被网站限制访问了（{song['name']}）")
        on_song(song["name"], charts)
    return {"listed": len(songs), "played": len(played), "fetched": len(todo), "complete": limit is None}
