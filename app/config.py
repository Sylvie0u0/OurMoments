"""设置：从环境变量读；仓库根目录有 .env 就先读进来（只认 KEY=VALUE 这种简单写法）。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env(ROOT / ".env")

WEB = ROOT / "web"
DATA = Path(os.getenv("DATA_DIR", ROOT / "data"))
DB_PATH = DATA / "moments.db"
UPLOADS = DATA / "uploads"
WORLD_FILE = Path(os.getenv("WORLD_FILE", ROOT / "world.txt"))
CAST_FILE = Path(os.getenv("CAST_FILE", ROOT / "cast.txt"))

HER_NAME = os.getenv("HER_NAME", "小满")
HIS_NAME = os.getenv("HIS_NAME", "江屿")

# 真模型：填了 OpenRouter 的 key 就用；不填就是演示模式（假数据，不花钱、不连网）
API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
FAKE = not API_KEY or os.getenv("FAKE", "").strip() in ("1", "true")
BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_HIM = os.getenv("MODEL_HIM", "anthropic/claude-sonnet-4.5")        # 他本人：用你平时聊天的那个
MODEL_CHEAP = os.getenv("MODEL_CHEAP", "google/gemini-2.5-flash")        # 别人：便宜的就行
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "google/gemini-2.5-flash-image")
IMAGES = os.getenv("MOMENTS_IMAGES", "0").strip() in ("1", "true")       # 别人发动态要不要真的画图（花钱，默认关）

# 时间：SPEED=60 时「10 分钟后」变成 10 秒后，演示用
SPEED = max(float(os.getenv("SPEED", "1")), 0.01)
QUIET = os.getenv("QUIET", "01:00-07:00")                 # 这段时间别人不发、不刷
BROWSE_TIMES = os.getenv("BROWSE_TIMES", "08:30,12:30,22:30")   # 他一天刷几次、大概几点
AUTO = os.getenv("AUTO", "1").strip() not in ("0", "false")     # 后台循环（测试里关掉）
