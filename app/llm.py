"""调模型（OpenRouter，OpenAI 兼容接口）。演示模式下这里一次都不会被调用。"""
from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import datetime

import httpx

from . import config

TIMEOUT = 90


def _headers() -> dict:
    return {"Authorization": f"Bearer {config.API_KEY}", "Content-Type": "application/json",
            "X-Title": "OurMoments"}


async def chat(messages: list, model: str, max_tokens: int = 1200, transport=None) -> str:
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport) as c:
        r = await c.post(f"{config.BASE_URL}/chat/completions", headers=_headers(),
                         json={"model": model, "messages": messages, "max_tokens": max_tokens})
    if r.status_code >= 400:
        raise RuntimeError(f"模型报错 {r.status_code}：{r.text[:200]}")
    return (r.json()["choices"][0]["message"].get("content") or "").strip()


def parse_json(text: str) -> dict:
    """模型回的 JSON：外面包着 ```json、前后有废话都能读；读不出来给空的。"""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return {}
    s = m.group(0)
    for attempt in (s, re.sub(r",\s*([}\]])", r"\1", s)):        # 第二次去掉多余的逗号
        try:
            d = json.loads(attempt)
            return d if isinstance(d, dict) else {}
        except ValueError:
            continue
    return {}


async def cheap_json(system: str, user: str, max_tokens: int = 1500, transport=None) -> dict:
    """别人（便宜模型）：只要 JSON。"""
    raw = await chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                     config.MODEL_CHEAP, max_tokens, transport)
    return parse_json(raw)


async def draw(prompt: str) -> str | None:
    """画一张图存进 uploads，返回 /uploads/...；失败 None。（OpenRouter 的出图模型：modalities 里带 image）"""
    try:
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(f"{config.BASE_URL}/chat/completions", headers=_headers(), json={
                "model": config.IMAGE_MODEL, "modalities": ["image", "text"],
                "messages": [{"role": "user", "content": prompt}]})
        msg = r.json()["choices"][0]["message"]
        url = msg["images"][0]["image_url"]["url"]
        data = base64.b64decode(url.split(",", 1)[1])
    except Exception as e:  # noqa: BLE001
        print(f"[朋友圈] 画图没画出来：{e}")
        return None
    return save_image(data)


def save_image(data: bytes, ext: str = "jpg") -> str:
    folder = config.UPLOADS / datetime.now().strftime("%Y%m")
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex[:12]}.{ext}"
    (folder / name).write_bytes(data)
    return f"/uploads/{folder.name}/{name}"


def image_part(url: str) -> dict | None:
    """/uploads/... → 发给看图模型的 data URL。"""
    if not url.startswith("/uploads/"):
        return None
    p = config.UPLOADS / url[len("/uploads/"):]
    if not p.exists():
        return None
    kind = "png" if p.suffix == ".png" else "jpeg"
    return {"type": "image_url", "image_url": {"url": f"data:image/{kind};base64,{base64.b64encode(p.read_bytes()).decode()}"}}
