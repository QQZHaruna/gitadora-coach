# GITADORA 分表抓取 Prompt（给 Muse 用）

> 用途:让 AI 助手通过浏览器把全部成绩抓成一张完整分表 CSV。
> 同目录下的 `gitadora_coach` 程序已经能做同样的事(`sync-full` 全量同步,结果在 `data/scores.json`),
> 平时用程序即可;这份 Prompt 留作备用,比如想要 CSV 格式、或程序抓取失效的时候。

把下面整段贴给 Muse 即可（需要能在浏览器里登录自己的 e-amusement 账号）。

---

帮我把我在 GITADORA（GALAXY WAVE DELTA）的全部成绩抓取成一张完整的分表 CSV，并和游戏内数据核对到完全一致。

## 数据源
e-amusement 的 GITADORA playdata 网站。页面都在这个前缀下：

`https://p.eagate.573.jp/game/gfdm/gitadora_galaxywave_delta/p/playdata/`

- 个人资料：`profile.html`
- Skill 对象曲：`skill.html?gtype=dm&stype=0`（旧曲）、`stype=1`（HOT）；GF 把 `gtype` 换成 `gf`
- 曲目列表、详情页、最近游玩：从 playdata 首页的菜单点进去，以页面上实际的链接为准

需要登录我的 KONAMI ID，我会自己在浏览器里完成登录（密码、验证码、passkey 你都不要代输，停下来等我）。

## 访问频率与中断续抓
- 详情页之间留间隔（大约每打开 5 个详情页停 1 分钟），从列表页点击进入详情页，不要直接拼 URL 猛刷。
- 开始前先数一下需要打开的详情页数量，告诉我预计耗时，再开始。
- 每抓完一批（例如 20 个详情页）就把 CSV 落盘一次，并在 `progress.json` 里记下已完成的曲目 ID。中断后从记录处继续，不要从头重抓。
- 如果页面变成登录页或报错页，立刻停下来告诉我，不要重试刷新。

## 第一步：先建模板，再填成绩
先把全部歌曲 × 全部谱面列全，生成模板，再往里填成绩。不要边抓边建表。

- 行粒度：一行 = 一张谱面。
- 列：`music_id, title, artist, bpm, version, hot, part, difficulty, level, notes, score, achievement_rate, rank, clear_status, max_combo, play_count, last_played, skill_value`
- `music_id`：网站详情页链接里的曲目 ID，作为主键。合并、去重、增量更新一律按 `(music_id, part, difficulty)`，不要按歌名（有同名曲）。
- `part` 取值：DM、GF_GUITAR、GF_BASS、DM_CLASSIC、GF_CLASSIC、GF_BASS_CLASSIC
- `difficulty`：BASIC / ADVANCED / EXTREME / MASTER
- `hot`：以 Skill 页面的分栏为准（`stype=1` 里出现的歌是 HOT）。Skill 页只列前 25 首，其余歌曲按「与这些 HOT 曲同一收录版本的标 1」推断，并在汇报里说明哪些是推断的。
- `notes, max_combo, play_count, last_played`：详情页上有就填，没有就留空，不要为了这几列额外打开别的页面。
- 歌名必须用网站上的原文逐字保存，特殊字符（Ё、Ф、♥ 等）绝不做 ASCII 化或规范化处理。

## 第二步：填成绩（多来源合并）
1. 曲目列表页：读取每张谱面的通关图标（クリア / フルコンボ / エクセレント）和旧版继承标记。
2. Skill 页面：skill 对象曲（HOT 25 + 旧曲 25）的精确达成率、skill 值，以页面显示为准。
3. 详情页：本作实际打过的谱面，从详情页读 score、达成率、クリア状态。

记录规则：
- 本作打过的：填 score、达成率、clear_status；rank 按下面的表由达成率推导（详情页的 rank 是图片，不要去读图）。
- 本作 0 次游玩但有通关图标的：属于旧版继承，clear_status 记「クリア（旧版継承）」，rank 用图标对应的等级，score 和达成率留空。
- 打了但没通关（FAILED）的：游戏不记录达成率和 rank，两项留空。

## Rank 推导（只由达成率决定）
SS ≥ 95.00% / S ≥ 80.00% / A ≥ 73.00% / B ≥ 63.00% / C < 63.00%

## Skill 计算与核对
- 单谱面 skill = (达成率% ÷ 100) × 难度值 × 20，小数点后第 2 位以下截断（不是四舍五入）。
- 每首歌只取 skill 最高的那张谱面计入总 skill（GF 要在吉他、贝斯两侧之间也只取最高的一张）；HOT 前 25 + 旧曲前 25 合计为总 skill。
- 抓完后必须核对三项，全部一致才算完成：
  1. 算出的 DM / GF 总 skill 与个人资料页显示的 skill 精确一致（到小数点后 2 位）。
  2. 算出的 HOT 25 / 旧曲 25 名单与 Skill 页面逐首一致（曲名、谱面、skill 值）。
  3. DM / GF 通关曲数与资料页的クリア曲数一致。
- 对不上就回去查漏抓或合并规则，不要将就，也不要手动改数字去凑。

## 交付
- 文件：`gitadora_scores.csv`，编码 UTF-8 with BOM（Excel 直接打开不乱码），保存在这份 Prompt 所在的文件夹。
- 汇报：总谱面行数、已填成绩的谱面数、DM / GF 各自的通关曲数与 skill 核对结果、`hot` 列中靠推断的曲数、抓取中跳过或失败的曲目清单。

## 后续增量更新（约定好，不要全量重抓）
以后我打完机，你只需读 playdata 首页的「最近游玩」（约 5 页 ≈ 一次 2 小时的量），按 `(music_id, part, difficulty)` 把新纪录合并进同一个 `gitadora_scores.csv`：只有刷新纪录才覆盖；新通关就升级 clear_status；rank 用达成率推导；遇到新歌先补模板行再填。合并完再做一次上面的三项核对。
