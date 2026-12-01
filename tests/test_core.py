"""离线测试：python -m unittest discover -s tests

HTML 片段按 2026-12 实际页面的标签和 class 写成（数值是真实页面上出现过的例子）。
"""

import sys
import unittest
from pathlib import Path

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gitadora_coach import analyze, eagate, gsv, scores  # noqa: E402

SKILL_HTML = """
<table class="skill_table_tb">
 <thead><tr><th class="sequence">譜面</th><th class="skill">曲別スキル</th><th class="achive">達成率</th><th class="difficult">難度値</th></tr></thead>
 <tbody>
  <tr><td class="music_cell"><div class="skill_box"><div class="title"><img class="jacket">
        <a class="text_link" href="music_detail.html?gtype=dm&sid=1&index=5&stype=1">チョンマゲ航空①便</a></div>
        <div class="music_seq_box"><div class="seq_icon part_DRUM"></div><div class="seq_icon diff_EXTREME"></div></div></div></td>
      <td class="skill_cell">145.45<span class="skill_pts">pts</span></td><td class="achive_cell">88.69%</td><td class="diff_cell">8.20</td></tr>
  <tr><td class="music_cell"><div class="skill_box"><div class="title"><img class="jacket">
        <a class="text_link" href="#">Bass Song</a></div>
        <div class="music_seq_box"><div class="seq_icon part_BASS"></div><div class="seq_icon diff_BASIC"></div></div></div></td>
      <td class="skill_cell">57.00<span class="skill_pts">pts</span></td><td class="achive_cell">MAX</td><td class="diff_cell">2.85</td></tr>
 </tbody>
</table>"""

PROFILE_HTML = """
<div class="profile_name_frame">TESTER</div>
<table class="play_data common_tb">
 <thead><tr><th class="item"></th><th class="gf">GF</th><th class="dm">DM</th></tr></thead>
 <tbody>
  <tr><td class="idx_tb">Skill</td><td>316.39</td><td>6337.18</td></tr>
  <tr><td class="zebra_black">全曲Skill</td><td class="zebra_black">316.39</td><td class="zebra_black">49538.21</td></tr>
  <tr><td class="zebra_black">クリア曲数</td><td class="zebra_black">11</td><td class="zebra_black">477</td></tr>
 </tbody>
</table>"""

STAGE_HTML = """
<div class="sr_list_tb">
 <div class="play_date">2026-12-01 16:44</div><br>
 <table class="sr_data_music_info_tb"><tbody><tr><td><div class="title">ONE DAY</div></td></tr>
   <tr><td><div class="artist">SARAH</div></td></tr></tbody></table>
 <table class="sr_data_score_tb"><tbody>
  <tr><th class="score_title">SCORE</th><th class="score_data">543043</th><td class="score_data_space"></td>
      <td class="score_data_diff dm_mst">7.55</td></tr>
  <tr><td class="score_title">PERFECT</td><td class="score_data">680</td><td class="score_data_perc">74%</td></tr>
  <tr><td class="score_title">GREAT</td><td class="score_data">163</td><td class="score_data_perc">18%</td><td class="score_skill">110.65pts</td></tr>
  <tr><td class="score_title">GOOD</td><td class="score_data">24</td><td class="score_data_perc">3%</td></tr>
  <tr><td class="score_title">OK</td><td class="score_data">9</td><td class="score_data_perc">1%</td></tr>
  <tr><td class="score_title">MISS</td><td class="score_data">35</td><td class="score_data_perc">4%</td></tr>
  <tr><td class="score_title">MAX COMBO</td><td class="score_data">197</td><td class="score_data_perc">21%</td></tr>
  <tr><td class="score_title">FAST</td><td class="score_data">158</td></tr>
  <tr><td class="score_title">SLOW</td><td class="score_data">38</td></tr>
  <tr><th class="score_title">達成率</th><th class="score_data">73.28%</th></tr>
 </tbody></table>
</div>
<div class="sr_list_tb"><div class="play_date">2026-12-01 16:40</div>
 <table class="sr_data_music_info_tb"><tbody><tr><td><div class="title">Bass Song</div></td></tr></tbody></table>
 <table class="sr_data_score_tb"><tbody><tr><th class="score_title">SCORE</th><th class="score_data">1</th>
   <td class="score_data_diff bass_bsc">2.85</td></tr></tbody></table></div>"""


def soup(html):
    return BeautifulSoup(html, "html.parser")


class SkillMath(unittest.TestCase):
    def test_skill_matches_values_seen_on_the_site(self):
        self.assertEqual(analyze.calc_skill(7.55, 73.28), 110.65)
        self.assertEqual(analyze.calc_skill(8.20, 88.69), 145.45)
        self.assertEqual(analyze.calc_skill(6.30, 92.94), 117.10)

    def test_skill_is_truncated_not_rounded(self):
        # 8.05 × 77.77% × 20 = 125.2097，截断是 125.20，四舍五入会变成 125.21
        self.assertEqual(analyze.calc_skill(8.05, 77.77), 125.20)

    def test_need_achievement_is_the_smallest_that_reaches_the_skill(self):
        for level, skill in ((8.20, 145.45), (7.10, 130.0), (9.92, 196.0)):
            need = analyze.need_achievement(level, skill)
            self.assertGreaterEqual(analyze.calc_skill(level, need), skill)
            self.assertLess(analyze.calc_skill(level, round(need - 0.01, 2)), skill)

    def test_allowed_greats_matches_the_article_example(self):
        # 文章例子：9.92、1671 notes、目标 196 → 40 个以下
        self.assertEqual(analyze.allowed_greats(1671, 9.92, 196), 40)
        self.assertIsNone(analyze.allowed_greats(1000, 5.0, 150))

    def test_target_defaults_to_next_250_step(self):
        self.assertEqual(analyze.resolve_target(6337.18, 0), 6500)
        self.assertEqual(analyze.resolve_target(6337.18, 7000), 7000)
        self.assertEqual(analyze.resolve_target(6337.18, 6000), 6500)

    def test_game_day_rolls_over_at_5am(self):
        self.assertEqual(analyze.game_day("2026-12-02 01:30", 5), "2026-12-01")
        self.assertEqual(analyze.game_day("2026-12-02 05:00", 5), "2026-12-02")


class Parsers(unittest.TestCase):
    def test_skill_table(self):
        records = eagate.parse_skill_table(soup(SKILL_HTML))
        self.assertEqual(
            records[0],
            {"name": "チョンマゲ航空①便", "part": "D", "diff": "EXT", "level": 8.2, "achievement": 88.69, "skill": 145.45},
        )
        self.assertEqual((records[1]["part"], records[1]["diff"], records[1]["achievement"]), ("B", "BAS", 100.0))

    def test_missing_skill_table_returns_none(self):
        self.assertIsNone(eagate.parse_skill_table(soup("<p>ログインしてください</p>")))

    def test_profile(self):
        profile = eagate.parse_profile(soup(PROFILE_HTML))
        self.assertEqual(profile["player_name"], "TESTER")
        self.assertEqual(profile["dm"], {"skill": 6337.18, "all_skill": 49538.21, "clear_count": 477.0})
        self.assertEqual(profile["gf"]["skill"], 316.39)

    def test_stage_results(self):
        plays = eagate.parse_stage_results(soup(STAGE_HTML))
        first = plays[0]
        self.assertEqual((first["at"], first["name"], first["part"], first["diff"]), ("2026-12-01 16:44", "ONE DAY", "D", "MAS"))
        self.assertEqual((first["level"], first["achievement"], first["skill"]), (7.55, 73.28, 110.65))
        self.assertEqual((first["perfect"], first["great"], first["miss"], first["fast"], first["slow"]), (680, 163, 35, 158, 38))
        self.assertEqual(first["notes"], 911)
        self.assertEqual((plays[1]["part"], plays[1]["diff"], plays[1]["notes"]), ("B", "BAS", None))


class Reference(unittest.TestCase):
    def test_garbled_names_are_merged_into_the_clean_one(self):
        raw = {
            "count": 100,
            "hot": [
                {"name": "チョンマゲ航空①便", "diff": "EXT", "part": "D", "diffValue": 8.2, "averageSkill": 150.0, "count": 30},
                {"name": "チョンマゲ航空?便", "diff": "EXT", "part": "D", "diffValue": 8.2, "averageSkill": 140.0, "count": 10},
                {"name": "What's up?", "diff": "MAS", "part": "D", "diffValue": 7.0, "averageSkill": 130.0, "count": 5},
            ],
            "other": [],
        }
        ref = gsv._normalize(raw, 6500)
        by_name = {r["name"]: r for r in ref["hot"]}
        self.assertEqual(set(by_name), {"チョンマゲ航空①便", "What's up?"})
        self.assertEqual(by_name["チョンマゲ航空①便"]["count"], 40)
        self.assertEqual(by_name["チョンマゲ航空①便"]["avg_skill"], 147.5)

    def test_compare_finds_below_average_and_missing(self):
        mine = [{"name": "A", "part": "D", "diff": "EXT", "level": 7.0, "achievement": 90.0, "skill": 126.0}]
        ref = {
            "scope": 6500,
            "players": 100,
            "hot": [
                {"name": "A", "part": "D", "diff": "EXT", "level": 7.0, "avg_skill": 130.0, "count": 50},
                {"name": "B", "part": "D", "diff": "MAS", "level": 7.5, "avg_skill": 135.0, "count": 40},
                {"name": "C", "part": "D", "diff": "MAS", "level": 9.5, "avg_skill": 152.0, "count": 20},
                {"name": "Rare", "part": "D", "diff": "MAS", "level": 7.5, "avg_skill": 140.0, "count": 2},
            ],
            "other": [],
        }
        below, missing = analyze.compare_with_reference(mine, [], ref, {"hot": 0.0, "other": 0.0}, level_high=8.1)
        self.assertEqual([(b["name"], b["gap"], b["need_ach"]) for b in below], [("A", 4.0, 92.86)])
        self.assertEqual([(m["name"], m["in_range"]) for m in missing], [("B", True), ("C", False)])


class Plan(unittest.TestCase):
    def setUp(self):
        self.below = [
            {"name": "A", "part": "D", "diff": "EXT", "level": 7.0, "pool": "hot", "gap": 4.0, "ach_delta": 2.86,
             "avg_skill": 130.0, "need_ach": 92.86},
        ]
        self.missing = [
            {"name": "B", "part": "D", "diff": "MAS", "level": 7.5, "pool": "hot", "avg_skill": 135.0, "rate": 0.4,
             "gain": 15.0, "need_enter": 80.01, "need_avg": 90.0, "in_range": True},
            {"name": "C", "part": "D", "diff": "MAS", "level": 9.5, "pool": "hot", "avg_skill": 152.0, "rate": 0.2,
             "gain": 32.0, "need_enter": 63.17, "need_avg": 80.0, "in_range": False},
        ]
        self.mine = {"A|D|EXT": {"name": "A", "part": "D", "diff": "EXT", "level": 7.0, "achievement": 90.0, "skill": 126.0}}

    def plan(self, state, today, mine=None):
        return analyze.update_plan(state, today, mine or self.mine, self.below, self.missing, [], 4, 7, 30)

    def test_picks_both_kinds_and_skips_out_of_range(self):
        state, events = self.plan({}, "2026-12-01")
        self.assertEqual([(f["name"], f["kind"], f["day"]) for f in state["focus"]], [("A", "below_avg", 1), ("B", "not_in_list", 1)])
        self.assertEqual(events, [])

    def test_rerun_same_day_is_stable(self):
        state, _ = self.plan({}, "2026-12-01")
        again, events = self.plan(state, "2026-12-01")
        self.assertEqual([f["key"] for f in again["focus"]], [f["key"] for f in state["focus"]])
        self.assertEqual(events, [])

    def test_achieved_song_leaves_the_plan(self):
        state, _ = self.plan({}, "2026-12-01")
        better = {"A|D|EXT": {**self.mine["A|D|EXT"], "achievement": 93.0, "skill": 130.2}}
        state, events = self.plan(state, "2026-12-03", better)
        self.assertEqual([(e["name"], e["outcome"]) for e in events], [("A", "achieved")])
        self.assertNotIn("A", [f["name"] for f in state["focus"]])

    def test_song_rotates_out_after_a_week_and_stays_on_cooldown(self):
        state, _ = self.plan({}, "2026-12-01")
        state, events = self.plan(state, "2026-12-08")
        self.assertEqual({(e["name"], e["outcome"]) for e in events}, {("A", "rotated"), ("B", "rotated")})
        self.assertEqual(state["focus"], [])  # 两首都在冷却，C 难度超出区间，不硬塞
        state, _ = self.plan(state, "2027-01-08")
        self.assertEqual({f["name"] for f in state["focus"]}, {"A", "B"})


LIST_HTML = """
<table class="music_table_tb common_tb"><thead><tr><th class="music_name">曲名</th><th class="music_bsc">BASIC</th>
 <th class="music_adv">ADVANCE</th><th class="music_ext">EXTREME</th><th class="music_mas">MASTER</th></tr></thead>
 <tbody>
  <tr><td class="music_cell"><div class="title_box"><a class="text_link" href="music_detail.html?gtype=dm&sid=2&index=0&cat=0&page=1">0時20分のRoulette</a></div></td>
      <td class=" score_data_rank icon-"></td><td class=" score_data_rank icon-"></td>
      <td class=" score_data_rank icon-"></td><td class=" score_data_rank icon-"></td></tr>
  <tr><td class="music_cell zebra_black"><div class="title_box"><a class="text_link" href="music_detail.html?gtype=dm&sid=2&index=4&cat=0&page=1">XIII</a></div></td>
      <td class="zebra_black score_data_rank icon-"></td><td class="zebra_black score_data_rank iconS"></td>
      <td class="zebra_black score_data_rank iconA"></td><td class="zebra_black score_data_rank icon-"></td></tr>
 </tbody></table>"""

DETAIL_HTML = """
<div class="live_title">XIII</div>
<div class="md_part_"></div>
<table class="md music_detail"><thead><tr><th class="diff_BASIC"><div class="diff_BASIC"><div class="diff_area">2.70</div></div></th></tr></thead>
 <tbody><tr><td class="idx_tb h l">プレー回数</td><td class="r">0 回</td></tr>
  <tr><td class="idx_tb h l">クリア回数</td><td class="r">0 回</td></tr>
  <tr><td class="idx_tb h l">最高ランク</td><td class="r score_data_clear "></td><td class="r score_data_rank none"></td></tr>
  <tr><td class="idx_tb h l">達成率</td><td class="r">-</td></tr>
  <tr><td class="idx_tb h l">ハイスコア</td><td class="r">0</td></tr>
  <tr><td class="idx_tb h l">MAX COMBO</td><td class="r">0</td></tr></tbody></table>
<div class="md_part_"></div>
<table class="md music_detail"><thead><tr><th class="diff_EXTREME"><div class="diff_EXTREME"><div class="diff_area">7.30</div></div></th></tr></thead>
 <tbody><tr><td class="idx_tb h l">プレー回数</td><td class="r">1 回</td></tr>
  <tr><td class="idx_tb h l">クリア回数</td><td class="r">1 回</td></tr>
  <tr><td class="idx_tb h l">最高ランク</td><td class="r score_data_clear "></td><td class="r score_data_rank A"></td></tr>
  <tr><td class="idx_tb h l">達成率</td><td class="r">76.76%</td></tr>
  <tr><td class="idx_tb h l">ハイスコア</td><td class="r">707440</td></tr>
  <tr><td class="idx_tb h l">MAX COMBO</td><td class="r">137</td></tr></tbody></table>"""


class Session(unittest.TestCase):
    def test_login_cookie_survives_cookies_set_by_the_server(self):
        session = eagate.make_session("M573SSID=abc; other=1")
        # 模拟网站中途下发了别的 cookie
        session.cookies.set("AWSALB", "xyz", domain="p.eagate.573.jp", path="/")
        prepared = session.prepare_request(requests.Request("GET", eagate.BASE.format(version="v") + "profile.html"))
        sent = dict(pair.split("=", 1) for pair in prepared.headers["Cookie"].split("; "))
        self.assertEqual(sent, {"M573SSID": "abc", "other": "1", "AWSALB": "xyz"})


class FullTable(unittest.TestCase):
    def test_music_list(self):
        songs = eagate.parse_music_list(soup(LIST_HTML))
        self.assertEqual([s["name"] for s in songs], ["0時20分のRoulette", "XIII"])
        self.assertEqual(songs[0]["ranks"], [None, None, None, None])
        self.assertEqual(songs[1]["ranks"], [None, "S", "A", None])
        self.assertIn("index=4", songs[1]["href"])
        self.assertIsNone(eagate.parse_music_list(soup("<p>error</p>")))

    def test_music_detail(self):
        charts = eagate.parse_music_detail(soup(DETAIL_HTML), "D")
        self.assertEqual([(c["diff"], c["level"], c["achievement"], c["play_count"], c["rank"]) for c in charts],
                         [("BAS", 2.7, None, 0, None), ("EXT", 7.3, 76.76, 1, "A")])
        self.assertEqual((charts[1]["score"], charts[1]["max_combo"], charts[1]["part"]), (707440, 137, "D"))

    def test_detail_then_plays_update_the_table(self):
        g = scores.game({}, "dm")
        scores.apply_detail(g, "XIII", eagate.parse_music_detail(soup(DETAIL_HTML), "D"), "2026-12-01 19:30")
        self.assertEqual(list(g["charts"]), ["XIII|D|EXT"])  # 没打过的 BASIC 不入表
        chart = g["charts"]["XIII|D|EXT"]
        self.assertEqual((chart["achievement"], chart["skill"], chart["play_count"]), (76.76, 112.06, 1))

        old = {"at": "2026-12-01 16:00", "name": "XIII", "part": "D", "diff": "EXT", "level": 7.3, "achievement": 70.0, "skill": 102.2}
        better = {"at": "2026-12-05 20:00", "name": "XIII", "part": "D", "diff": "EXT", "level": 7.3, "achievement": 80.0, "skill": 116.8}
        worse = {"at": "2026-12-05 20:05", "name": "XIII", "part": "D", "diff": "EXT", "level": 7.3, "achievement": 60.0, "skill": 87.6}
        scores.apply_plays(g, [old, better, worse])
        scores.apply_plays(g, [old, better, worse])  # 同一批记录再吃一遍，次数不能重复加
        self.assertEqual((chart["achievement"], chart["skill"], chart["play_count"]), (80.0, 116.8, 3))
        self.assertEqual(chart["last_played"], "2026-12-05 20:05")

    def test_sync_only_fetches_new_or_changed_songs(self):
        played = [
            {"name": "New", "ranks": [None, "A", None, None]},
            {"name": "Same", "ranks": [None, "S", "A", None]},
            {"name": "Changed", "ranks": [None, "S", "S", None]},
            {"name": "OldFormat", "ranks": ["SS", None, None, None]},
        ]
        synced = {
            "Same": {"date": "2026-12-01", "ranks": [None, "S", "A", None]},
            "Changed": {"date": "2026-12-01", "ranks": [None, "S", "A", None]},
            "OldFormat": "2026-12-01",
        }
        todo = scores.select_songs_to_sync(played, synced, "2026-12-20")
        self.assertEqual([s["name"] for s in todo], ["New", "Changed"])
        self.assertEqual(synced["OldFormat"], {"date": "2026-12-01", "ranks": ["SS", None, None, None]})
        # force：今天已经抓过且没变化的不重复抓，其余全部重抓
        same_day = scores.select_songs_to_sync(played, synced, "2026-12-01", force=True)
        self.assertEqual([s["name"] for s in same_day], ["New", "Changed"])
        later = scores.select_songs_to_sync(played, synced, "2026-12-20", force=True)
        self.assertEqual([s["name"] for s in later], ["New", "Same", "Changed", "OldFormat"])

    def test_skill_table_fills_missing_charts(self):
        g = scores.game({}, "dm")
        scores.apply_skill_table(g, [{"name": "A", "part": "D", "diff": "EXT", "level": 7.0, "achievement": 90.0, "skill": 126.0}])
        self.assertEqual(g["charts"]["A|D|EXT"]["skill"], 126.0)
        self.assertEqual(scores.summary(g)["charts"], 1)

    def test_near_entry_ranks_by_gain_and_skips_listed_songs(self):
        charts = {
            "N|D|EXT": {"name": "N", "part": "D", "diff": "EXT", "level": 7.5, "achievement": 78.0, "skill": 117.0, "play_count": 2},
            "N|D|ADV": {"name": "N", "part": "D", "diff": "ADV", "level": 5.0, "achievement": 95.0, "skill": 95.0, "play_count": 1},
            "Far|D|EXT": {"name": "Far", "part": "D", "diff": "EXT", "level": 5.0, "achievement": 80.0, "skill": 80.0, "play_count": 1},
            "Mine|D|EXT": {"name": "Mine", "part": "D", "diff": "EXT", "level": 8.0, "achievement": 79.0, "skill": 126.4, "play_count": 9},
        }
        near = analyze.near_entry_candidates(charts, {"Mine"}, {"N": "hot"}, {"hot": 118.0, "other": 120.0})
        self.assertEqual([(n["name"], n["diff"], n["pool"], n["need_enter"], n["potential"]) for n in near],
                         [("N", "EXT", "hot", 78.68, 3.5)])


if __name__ == "__main__":
    unittest.main()
