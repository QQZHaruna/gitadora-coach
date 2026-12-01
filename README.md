# GITADORA 练习助手

打完机后在手机看板上点一下「抓分」，程序从 e-amusement 抓取 GITADORA 成绩，
按 note 文章《DrumMania上達論》的方法挑出课题曲，更新看板并推送到手机。不点就不运行。

## 它做什么

1. **抓分**：资料页、skill 对象曲（HOT 25 + 旧曲 25）、最近 20 次游玩记录。一次运行约 8 个请求，间隔 2 秒，
   skill 对象曲每次都从官方页面重新读，并和资料页的总分核对。
   网站只保留最近 20 次游玩；一次打超过 20 首时，中途点一次「抓分」可以把前面的也记下来。
   **全量分表**（`data/scores.json`）：每张打过的谱面一条记录。平时靠技能表和游玩记录增量更新；
   「同步全量分表」先扫 37 个列表页（约 75 秒），只打开「没同步过」或「评级图标有变化」的曲子的详情页
   （每页间隔 6 秒）。一次最多抓 100 首，没抓完的下次接着抓。
   这个上限是实测出来的：连续访问 16~17 分钟后网站就不再返回成绩内容，所以不做长时间的连续抓取。
2. **对比**：从 gsv.fun 取「目标分段」玩家的稼ぎ曲统计，找出你比平均低的曲、大家收录而你没有的曲。
3. **排课题曲**：同时 4 首，两类各半；达成就换下，练满 7 天没达成也换下，30 天后才会再被选中。
4. **看板**：`site/index.html`，手机优先。包含课题曲、最近一次游玩、成绩变化、候选曲、计算器、skill 曲线。
5. **点评**：配置了 DeepSeek key 时，生成一小段文字点评（数字都由程序算好，模型只组织语言）。
6. **推送**：Server酱 / WxPusher / ntfy / Bark / Telegram / Discord，配哪个发哪个。

## 本机使用

```powershell
pip install -r requirements.txt
```

```powershell
python -m gitadora_coach set-cookie
```

KONAMI 的登录页会拒绝由程序控制的浏览器，所以登录在你平时用的浏览器里做。`set-cookie` 会告诉你
怎么从浏览器里复制登录 cookie（`M573SSID`），粘贴后写进 `.env`，输入时不回显。

```powershell
python -m gitadora_coach check
```

```powershell
python -m gitadora_coach run --no-push
```

| 命令 | 作用 |
|---|---|
| `set-cookie` | 把浏览器里的登录 cookie 存进 `.env` |
| `check` | 只验证 cookie 是否有效，不写文件 |
| `run` | 抓取 → 分析 → 生成看板 → 推送（`--no-push` `--no-llm` `--save-raw`） |
| `sync-full` | 同步全量分表：只抓没同步过或评级有变化的曲子（`--limit N` 这次最多抓 N 首，`--force` 全部重抓） |
| `import 文件.json` | 用现成的快照代替抓取 |
| `demo --player-id N` | 不登录，用 gsv.fun 上的公开技能表演示 |
| `push-test` | 发一条测试推送 |

测试：`python -m unittest discover -s tests`

## 设置

- `config.toml`：机种、目标 skill、课题曲数量和轮换天数。不敏感，可以提交。
- `.env`（本机）或 GitHub Secrets（云端）：`EAGATE_COOKIE`、推送密钥、`DEEPSEEK_API_KEY`。**不要提交。**

## 云端部署（GitHub Actions + GitHub Pages）

工作流在 `.github/workflows/fetch.yml`：**只在手动触发时运行**（看板上的「抓分」按钮，或 GitHub 网页 / App 里的 Run workflow）。
想改成每天自动跑，按文件开头的注释加一段 `schedule` 即可。触发时可以选 `mode`：`quick` 是平时的抓分，
`full` 会先同步全量分表再抓分（看板底部的「同步全量分表」按钮）。

1. 在 GitHub 新建一个**私有**仓库，把这个文件夹推上去。
2. 仓库 Settings → Pages → Source 选 **GitHub Actions**。
3. 仓库 Settings → Secrets and variables → Actions，添加：
   - `EAGATE_COOKIE`（必填，内容同本机 `.env` 里那一行等号后面的部分）
   - 推送渠道对应的密钥，例如 `SERVERCHAN_KEY` 或 `WXPUSHER_SPT`
   - `DEEPSEEK_API_KEY`（可选）
4. 第一次要在 Actions 页面手动运行 `gitadora-fetch`（这时看板还不存在），成功后看板地址会显示在运行结果里。
5. 手机打开看板 → 添加到主屏幕。在 GitHub 创建一个只给这个仓库「Actions: Read and write」权限的
   fine-grained token，填进看板底部的「抓分设置」（只存在手机浏览器里）。之后点「下机了，抓分」，
   页面会等云端跑完（约 1~2 分钟）后自动刷新。

注意：

- 私有仓库的 Pages 需要 GitHub Pro；免费账号要么把仓库设为公开，要么接受看板网址是公开的
  （页面带 noindex，但知道网址的人都能看到你的成绩）。
- cookie 过期后程序会推送「成绩没有更新」，这时在浏览器里重新登录，把新的 cookie 更新到 `.env` 和 Secrets。
  隔很久才抓一次时 cookie 更容易过期；如果嫌频繁，可以加一个每天只访问资料页的保活任务（不调用 DeepSeek，不推送）。
- 还没验证过的事：e-amusement 是否接受来自 GitHub 机房 IP 的请求、cookie 能撑多久。
  如果机房 IP 被拒，退路是换成日本区域的云服务器跑同一套代码（`python -m gitadora_coach run` + cron）。

## 文件

```
gitadora_coach/
  eagate.py     抓取和解析 e-amusement 页面
  gsv.py        gsv.fun 稼ぎ曲统计（按天缓存）
  scores.py     全量分表的存储和增量更新
  analyze.py    适正难度、候选曲、课题曲轮换
  llm.py        DeepSeek 点评
  report.py     看板和推送文字
  notify.py     推送渠道
  pipeline.py   一次完整运行
  dashboard.html 看板模板
data/           快照、历史、课题曲状态、累积的游玩记录、全量分表（云端运行后自动提交）
site/           生成的看板（不提交）
GITADORA分表抓取Prompt.md   让 AI 助手通过浏览器抓全量分表的 Prompt（程序的 sync-full 已能做同样的事，留作备用）
```
