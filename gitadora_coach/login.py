"""保存登录 cookie。

KONAMI 的登录页会拒绝由程序控制的浏览器（返回 403），所以登录必须在你平时用的浏览器里做，
再把登录后的 cookie 交给程序。cookie 只写进本机的 .env，输入时不回显。
"""

from __future__ import annotations

import getpass
from pathlib import Path

from .config import ROOT

HOW_TO = """怎么拿到 cookie（Chrome / Edge，已经登录 e-amusement 的那个浏览器）：
  1. 打开 https://p.eagate.573.jp/ 的任意页面，按 F12
  2. 上方选 Application（应用）→ 左侧 Cookies → https://p.eagate.573.jp
  3. 找到名字是 M573SSID 的那一行，双击 Value 一栏，复制它的值
"""


def save_cookie_to_env(cookie_header: str, env_path: Path | None = None) -> Path:
    env_path = env_path or ROOT / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    lines = [line for line in lines if not line.strip().startswith("EAGATE_COOKIE=")]
    lines.append(f"EAGATE_COOKIE={cookie_header}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return env_path


def normalize_cookie(value: str) -> str:
    """只贴了值就补上名字；贴的是完整的 'name=value; ...' 就原样使用。"""
    value = value.strip().strip("\"'")
    if not value:
        return ""
    return value if "=" in value else f"M573SSID={value}"


def prompt_and_save() -> bool:
    print(HOW_TO)
    value = normalize_cookie(getpass.getpass("把 M573SSID 的值粘贴到这里后回车（不会显示出来）："))
    if not value:
        print("没有输入内容，已取消。")
        return False
    path = save_cookie_to_env(value)
    print(f"已写入 {path}。接着运行 `python -m gitadora_coach check` 验证。")
    return True
