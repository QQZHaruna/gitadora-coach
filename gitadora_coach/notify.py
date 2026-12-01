"""手机推送。配置了哪个渠道的环境变量就发哪个，可以同时配多个；一个都没配就只打印。

- NTFY_TOPIC（可选 NTFY_SERVER）：ntfy，iOS / Android 都有 App，免注册
- BARK_KEY（可选 BARK_SERVER）：Bark，iOS
- TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID：Telegram 机器人
- SERVERCHAN_KEY：Server酱 Turbo（微信服务号 / 企业微信等通道，在它的后台选）
- WXPUSHER_SPT：WxPusher 极简推送（它自己的 App，或绑定微信 ClawBot 后在微信里收）
- DISCORD_WEBHOOK：Discord 频道 webhook
"""

from __future__ import annotations

import os

import requests

TIMEOUT = 20


def _ntfy(title: str, body: str, url: str) -> None:
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    payload = {"topic": os.environ["NTFY_TOPIC"], "title": title, "message": body}
    if url:
        payload["click"] = url
    requests.post(server, json=payload, timeout=TIMEOUT).raise_for_status()


def _bark(title: str, body: str, url: str) -> None:
    server = os.environ.get("BARK_SERVER", "https://api.day.app").rstrip("/")
    payload = {"title": title, "body": body, "group": "GITADORA"}
    if url:
        payload["url"] = url
    requests.post(f"{server}/{os.environ['BARK_KEY']}", json=payload, timeout=TIMEOUT).raise_for_status()


def _telegram(title: str, body: str, url: str) -> None:
    text = f"{title}\n\n{body}" + (f"\n\n{url}" if url else "")
    requests.post(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage",
        json={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text, "disable_web_page_preview": True},
        timeout=TIMEOUT,
    ).raise_for_status()


def _serverchan(title: str, body: str, url: str) -> None:
    desp = body.replace("\n", "\n\n") + (f"\n\n[打开看板]({url})" if url else "")
    requests.post(
        f"https://sctapi.ftqq.com/{os.environ['SERVERCHAN_KEY']}.send",
        data={"title": title[:32], "desp": desp},
        timeout=TIMEOUT,
    ).raise_for_status()


def _wxpusher(title: str, body: str, url: str) -> None:
    payload = {"spt": os.environ["WXPUSHER_SPT"], "summary": title[:90], "content": f"{title}\n\n{body}", "contentType": 1}
    if url:
        payload["url"] = url
    resp = requests.post("https://wxpusher.zjiecode.com/api/send/message/simple-push", json=payload, timeout=TIMEOUT)
    resp.raise_for_status()
    if resp.json().get("code") != 1000:  # 这个接口失败时也返回 HTTP 200，要看 code
        raise requests.RequestException("WxPusher 拒绝了这条消息")


def _discord(title: str, body: str, url: str) -> None:
    content = f"**{title}**\n{body}" + (f"\n{url}" if url else "")
    requests.post(os.environ["DISCORD_WEBHOOK"], json={"content": content[:1900]}, timeout=TIMEOUT).raise_for_status()


CHANNELS = {
    "ntfy": ("NTFY_TOPIC", _ntfy),
    "bark": ("BARK_KEY", _bark),
    "telegram": ("TELEGRAM_BOT_TOKEN", _telegram),
    "serverchan": ("SERVERCHAN_KEY", _serverchan),
    "wxpusher": ("WXPUSHER_SPT", _wxpusher),
    "discord": ("DISCORD_WEBHOOK", _discord),
}


def configured_channels() -> list[str]:
    return [name for name, (env, _) in CHANNELS.items() if os.environ.get(env, "").strip()]


def send(title: str, body: str, url: str = "") -> list[str]:
    """发到所有已配置的渠道，返回成功的渠道名。单个渠道失败不影响其他渠道。"""
    sent = []
    channels = configured_channels()
    if not channels:
        print("[push] 没有配置推送渠道，只在这里显示：")
        print(f"  {title}\n" + "\n".join("  " + line for line in body.splitlines()))
        return sent
    for name in channels:
        try:
            CHANNELS[name][1](title, body, url)
            sent.append(name)
        except (requests.RequestException, KeyError) as exc:
            # 不打印异常全文：里面可能带着含密钥的请求地址
            print(f"[push] {name} 发送失败（{type(exc).__name__}）")
    return sent
