"""配置读取：config.toml 放非敏感设置，敏感值（cookie、推送密钥）只从环境变量 / .env 读。"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

GAME_LABELS = {"dm": "DrumMania", "gf": "GuitarFreaks"}
# e-amusement 的 gtype -> gsv.fun 的 GameType
GSV_TYPE = {"dm": "d", "gf": "g"}


@dataclass
class Config:
    version: str = "galaxywave_delta"
    game_types: list[str] = field(default_factory=lambda: ["dm", "gf"])
    targets: dict[str, float] = field(default_factory=dict)
    focus_count: int = 4
    rotate_days: int = 7
    cooldown_days: int = 30
    utc_offset_hours: float = 9
    day_start_hour: int = 5
    dashboard_url: str = ""
    github_repo: str = ""
    data_dir: Path = ROOT / "data"
    site_dir: Path = ROOT / "site"

    def now(self) -> datetime:
        return datetime.now(timezone(timedelta(hours=self.utc_offset_hours)))

    def today(self) -> str:
        """游戏日：凌晨 day_start_hour 点之前仍算前一天（通宵打机不会被拆成两天）。"""
        return (self.now() - timedelta(hours=self.day_start_hour)).strftime("%Y-%m-%d")


def load_dotenv(path: Path | None = None) -> None:
    """把 .env 里的 KEY=VALUE 读进环境变量（已存在的环境变量优先）。"""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def load_config(path: Path | None = None) -> Config:
    load_dotenv()
    path = path or ROOT / "config.toml"
    cfg = Config()
    if path.exists():
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        cfg.version = raw.get("version", cfg.version)
        cfg.game_types = [g for g in raw.get("game_types", cfg.game_types) if g in GAME_LABELS]
        cfg.targets = {k: float(v) for k, v in raw.get("target", {}).items() if k in GAME_LABELS}
        plan = raw.get("plan", {})
        cfg.focus_count = int(plan.get("focus_count", cfg.focus_count))
        cfg.rotate_days = int(plan.get("rotate_days", cfg.rotate_days))
        cfg.cooldown_days = int(plan.get("cooldown_days", cfg.cooldown_days))
        time_cfg = raw.get("time", {})
        cfg.utc_offset_hours = float(time_cfg.get("utc_offset_hours", cfg.utc_offset_hours))
        cfg.day_start_hour = int(time_cfg.get("day_start_hour", cfg.day_start_hour))
        site = raw.get("site", {})
        cfg.dashboard_url = site.get("dashboard_url", cfg.dashboard_url)
        cfg.github_repo = site.get("github_repo", cfg.github_repo)
    # 云端可以用环境变量覆盖看板地址
    cfg.dashboard_url = os.environ.get("DASHBOARD_URL", cfg.dashboard_url)
    cfg.github_repo = os.environ.get("GITHUB_REPOSITORY", cfg.github_repo)
    return cfg
