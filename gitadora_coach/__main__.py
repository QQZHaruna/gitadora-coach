"""命令行入口：python -m gitadora_coach <命令>"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import eagate, gsv, notify, pipeline
from .config import GAME_LABELS, load_config


def cmd_run(args, cfg) -> int:
    return pipeline.run(cfg, push=not args.no_push, use_llm=not args.no_llm, save_raw=args.save_raw)


def cmd_check(args, cfg) -> int:
    """只验证登录是否有效，不抓游玩记录、不写任何文件。"""
    try:
        snap = eagate.fetch_snapshot(os.environ.get("EAGATE_COOKIE", ""), cfg.version, cfg.game_types, with_history=False)
    except (eagate.SessionExpired, eagate.PageStructureError) as exc:
        print(f"失败：{exc}")
        return 2
    print(f"登录有效，玩家：{snap['player_name']}")
    for gtype in cfg.game_types:
        game = snap["games"][gtype]
        computed = sum(r["skill"] for pool in ("hot", "other") for r in game[pool])
        official = snap["profile"][gtype].get("skill")
        print(
            f"  {GAME_LABELS[gtype]}: HOT {len(game['hot'])} 首 + 旧曲 {len(game['other'])} 首，"
            f"合计 {computed:.2f}，资料页显示 {official}"
        )
    return 0


def cmd_sync_full(args, cfg) -> int:
    return pipeline.full_sync(cfg, limit=args.limit, force=args.force)


def cmd_set_cookie(args, cfg) -> int:
    from .login import prompt_and_save

    return 0 if prompt_and_save() else 1


def cmd_demo(args, cfg) -> int:
    """不登录，用 gsv.fun 上公开的一份技能表跑完整流程，数据写到 data_demo/ 和 site_demo/。"""
    cfg.data_dir = cfg.data_dir.with_name("data_demo")
    cfg.site_dir = cfg.site_dir.with_name("site_demo")
    snapshot = gsv.fetch_public_user(cfg.version, args.player_id)
    snapshot["plays"] = {}
    return pipeline.run(cfg, push=False, use_llm=args.llm, snapshot=snapshot)


def cmd_import(args, cfg) -> int:
    """用一份现成的快照 JSON（结构同 eagate.fetch_snapshot 的返回值）代替抓取，其余流程照常。"""
    snapshot = json.loads(Path(args.file).read_text(encoding="utf-8"))
    snapshot.setdefault("plays", {})
    return pipeline.run(cfg, push=args.push, use_llm=not args.no_llm, snapshot=snapshot)


def cmd_push_test(args, cfg) -> int:
    channels = notify.configured_channels()
    if not channels:
        print("没有配置任何推送渠道（见 README 的「推送」一节）。")
        return 1
    sent = notify.send("GITADORA 推送测试", "看到这条说明推送配置好了。", cfg.dashboard_url)
    print(f"已配置：{', '.join(channels)}；发送成功：{', '.join(sent) or '无'}")
    return 0 if sent else 1


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows 控制台默认编码打不出日文曲名
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="gitadora_coach", description="GITADORA 抓分 + 练习曲推荐")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="抓取、分析、生成看板并推送")
    p.add_argument("--no-push", action="store_true", help="不推送，只在终端显示")
    p.add_argument("--no-llm", action="store_true", help="不调用 DeepSeek 生成点评")
    p.add_argument("--save-raw", action="store_true", help="把抓到的原始 HTML 存到 data/raw（调试用）")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("sync-full", help="同步全量分表：只重抓没同步过或评级有变化的曲子")
    p.add_argument("--limit", type=int, default=None, help="这次最多抓 N 首（默认 100）")
    p.add_argument("--force", action="store_true", help="不管有没有变化，全部重抓（仍受每次上限约束）")
    p.set_defaults(func=cmd_sync_full)

    p = sub.add_parser("check", help="验证登录 cookie 是否有效")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("set-cookie", help="把浏览器里的登录 cookie 存进 .env")
    p.set_defaults(func=cmd_set_cookie)

    p = sub.add_parser("demo", help="用公开数据演示（不需要登录）")
    p.add_argument("--player-id", type=int, required=True, help="gsv.fun 上的 playerId")
    p.add_argument("--llm", action="store_true", help="演示时也生成 DeepSeek 点评")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("import", help="导入一份快照 JSON 代替抓取")
    p.add_argument("file", help="快照 JSON 文件路径")
    p.add_argument("--push", action="store_true", help="分析完后推送")
    p.add_argument("--no-llm", action="store_true", help="不调用 DeepSeek 生成点评")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("push-test", help="发一条测试推送")
    p.set_defaults(func=cmd_push_test)

    args = parser.parse_args()
    return args.func(args, load_config())


if __name__ == "__main__":
    sys.exit(main())
