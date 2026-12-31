"""后台循环：每隔一会儿看看有没有到点的事、别人要不要发动态、他该不该刷一下。"""
from __future__ import annotations

import asyncio
import json
import random
from datetime import datetime, timedelta

from . import config, db, him, moments, others
from .people import cast

TICK = 60          # 真实世界里多久看一次（秒）；SPEED 大的时候会更勤快


def _hm(s: str) -> tuple[int, int]:
    h, m = s.strip().split(":")[:2]
    return int(h), int(m)


def quiet(now: datetime | None = None) -> bool:
    """QUIET=01:00-07:00：这段时间别人不发、不刷（可以跨午夜，比如 23:00-07:00）。"""
    now = now or datetime.now().astimezone()
    try:
        a, b = (x for x in config.QUIET.split("-"))
        (ah, am), (bh, bm) = _hm(a), _hm(b)
    except ValueError:
        return False
    t, start, end = now.hour * 60 + now.minute, ah * 60 + am, bh * 60 + bm
    return start <= t < end if start <= end else (t >= start or t < end)


async def run(j: dict) -> None:
    p = json.loads(j["payload"] or "{}")
    k = j["kind"]
    if k == "him_her_post":
        await him.on_her_post(int(p["mid"]))
    elif k == "him_her_comment":
        await him.on_her_comment(int(p["cid"]))
    elif k == "others_plan":
        await others.plan(int(p["mid"]))
    elif k == "others_watch":
        await others.watch(int(p["mid"]))
    elif k == "other_act":
        others.act(p)
    elif k == "other_reply":
        await others.reply(p)
    elif k == "him_browse":
        await him.browse(p.get("focus"))


async def tick_jobs(limit: int = 10) -> int:
    """到点的事做掉。出错的 10 分钟后再试，3 小时还不行就算了。返回做了几件。"""
    is_quiet = quiet()
    n = 0
    for j in db.q("SELECT * FROM jobs WHERE status = 'todo' AND due_at <= ? ORDER BY due_at LIMIT ?",
                  (moments.now().isoformat(timespec="seconds"), limit)):
        if is_quiet and j["kind"].startswith("other"):
            continue                                  # 别人半夜不刷朋友圈（他的照常）
        db.x("UPDATE jobs SET status = 'running' WHERE id = ?", (j["id"],))
        try:
            await run(j)
            ok = True
        except Exception as e:  # noqa: BLE001
            print(f"[朋友圈] {j['kind']} 出错：{e}")
            ok = moments.now() - datetime.fromisoformat(j["created_at"]) > timedelta(hours=3)
        if ok:
            db.x("UPDATE jobs SET status = 'done' WHERE id = ?", (j["id"],))
            n += 1
        else:
            retry = moments.now() + timedelta(seconds=600 / config.SPEED)
            db.x("UPDATE jobs SET status = 'todo', due_at = ? WHERE id = ?", (retry.isoformat(timespec="seconds"), j["id"]))
    return n


async def tick_posts(minutes: float) -> None:
    """别人按设定的频率发动态：每人每 minutes 分钟掷一次骰子（一天按醒着 18 小时算），4 小时内最多一条。"""
    if quiet():
        return
    for c in cast():
        if random.random() >= c["rate"] / 7 / (18 * 60 / minutes):
            continue
        last = db.q("SELECT created_at FROM moments WHERE author = ? ORDER BY id DESC LIMIT 1", (c["id"],))
        if last and (moments.now() - datetime.fromisoformat(last[0]["created_at"])).total_seconds() * config.SPEED < 4 * 3600:
            continue
        try:
            await others.post(c)
        except Exception as e:  # noqa: BLE001
            print(f"[朋友圈] {c['name']} 发动态出错：{e}")


def due_browse(now: datetime | None = None) -> str | None:
    """BROWSE_TIMES 里到点、今天还没刷过的那一次（错过两小时就算了）。"""
    now = now or datetime.now().astimezone()
    done = json.loads(db.get_kv("browse_done") or "[]")
    for t in config.BROWSE_TIMES.split(","):
        try:
            h, m = _hm(t)
        except ValueError:
            continue
        key = f"{now:%Y-%m-%d} {h:02d}:{m:02d}"
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if key not in done and at <= now < at + timedelta(hours=2):
            db.set_kv("browse_done", json.dumps((done + [key])[-12:]))
            return key
    return None


async def loop() -> None:
    db.x("UPDATE jobs SET status = 'todo' WHERE status = 'running'")      # 上次关掉时做到一半的
    tick = max(TICK / config.SPEED, 1.0)
    n = 0
    while True:
        try:
            await tick_jobs()
            if due_browse():
                await him.browse()
            if n % 10 == 0:                                   # 大约「每 10 分钟」掷一次
                await tick_posts(10)
        except Exception as e:  # noqa: BLE001
            print(f"[朋友圈] 循环出错：{e}")
        n += 1
        await asyncio.sleep(tick)
