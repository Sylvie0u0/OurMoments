"""演示站入口（Starlette）。启动：uvicorn app.main:app --port 8000"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import random
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import config, db, him, jobs, llm, moments, others
from .people import HER, cast, public

MAX_IMAGES = 9


async def body(request: Request) -> dict:
    try:
        d = await request.json()
        return d if isinstance(d, dict) else {}
    except (json.JSONDecodeError, ValueError):
        return {}


def err(msg: str, code: int = 400) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=code)


def save_data_url(url: str) -> str | None:
    """前端传来的 data:image/...;base64,... → 缩到最长边 1600 存起来。"""
    try:
        from PIL import Image
        raw = base64.b64decode(url.split(",", 1)[1])
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail((1600, 1600))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=85)
        return llm.save_image(out.getvalue())
    except Exception:  # noqa: BLE001
        return None


def state() -> dict:
    new = [n for n in moments.notices() if n["new"]]
    return {"feed": moments.feed(), "people": public(), "demo": config.FAKE, "speed": config.SPEED,
            "cover": db.get_kv("cover") or "", "new": len(new), "new_from": new[0]["who"] if new else "",
            "pending": len(db.q("SELECT id FROM jobs WHERE status = 'todo'"))}


async def index(request: Request):
    return FileResponse(config.WEB / "index.html", headers={"Cache-Control": "no-cache"})


async def get_state(request: Request):
    return JSONResponse(state())


async def post(request: Request):
    d = await body(request)
    imgs = [u for u in (save_data_url(x) for x in (d.get("images") or [])[:MAX_IMAGES] if isinstance(x, str)) if u]
    try:
        moments.add_post(HER, str(d.get("content") or ""), images=imgs)
    except ValueError as e:
        return err(str(e))
    return JSONResponse(state())


async def like(request: Request):
    d = await body(request)
    if not moments.get(int(d.get("mid") or 0)):
        return err("这条不在了", 404)
    moments.like(int(d["mid"]), HER, bool(d.get("on", True)))
    return JSONResponse(state())


async def comment(request: Request):
    d = await body(request)
    c = moments.add_comment(int(d.get("mid") or 0), HER, str(d.get("content") or ""), d.get("reply_to") or None)
    return JSONResponse(state()) if c else err("写点什么")


async def delete(request: Request):
    d = await body(request)
    ok = moments.delete_post(int(d["mid"]), HER) if d.get("mid") else moments.delete_comment(int(d.get("cid") or 0), HER)
    return JSONResponse(state()) if ok else err("只能删自己的", 403)


async def notices(request: Request):
    return JSONResponse({"notices": moments.notices(), "people": public()})


async def notices_seen(request: Request):
    moments.notices_seen()
    return JSONResponse(state())


async def cover(request: Request):
    u = save_data_url(str((await body(request)).get("image") or ""))
    if not u:
        return err("这张图读不出来")
    db.set_kv("cover", u)
    return JSONResponse(state())


async def demo(request: Request):
    """演示面板上的几个按钮。"""
    what = request.path_params["what"]
    if what == "others_post":
        c = random.choice(cast())
        await others.post(c)
    elif what == "him_browse":
        await him.browse()
    elif what == "him_post":
        await him.post_now()
    elif what == "fast_forward":                          # 快进：排着的事全部马上做（做的过程中新排的也做，最多几轮）
        for _ in range(4):
            db.x("UPDATE jobs SET due_at = ? WHERE status = 'todo'", (moments.now().isoformat(timespec="seconds"),))
            if not await jobs.tick_jobs(limit=50):
                break
    else:
        return err("没有这个按钮", 404)
    return JSONResponse(state())


async def reset(request: Request):
    db.wipe()
    return JSONResponse(state())


@asynccontextmanager
async def lifespan(app):
    db.init()
    config.UPLOADS.mkdir(parents=True, exist_ok=True)
    print(f"[朋友圈] {'演示模式（假数据，不连网）' if config.FAKE else '真模型模式：' + config.MODEL_HIM + ' / ' + config.MODEL_CHEAP}"
          f"，速度 ×{config.SPEED:g}")
    task = asyncio.create_task(jobs.loop()) if config.AUTO else None
    yield
    if task:
        task.cancel()


routes = [
    Route("/", index),
    Route("/api/state", get_state),
    Route("/api/post", post, methods=["POST"]),
    Route("/api/like", like, methods=["POST"]),
    Route("/api/comment", comment, methods=["POST"]),
    Route("/api/delete", delete, methods=["POST"]),
    Route("/api/notices", notices),
    Route("/api/notices/seen", notices_seen, methods=["POST"]),
    Route("/api/cover", cover, methods=["POST"]),
    Route("/api/demo/{what}", demo, methods=["POST"]),
    Route("/api/reset", reset, methods=["POST"]),
    Mount("/static", StaticFiles(directory=config.WEB), name="static"),
    Mount("/uploads", StaticFiles(directory=config.UPLOADS, check_dir=False), name="uploads"),
]

app = Starlette(routes=routes, lifespan=lifespan)
