"""朋友圈本身：发动态、点赞、评论、删除、给前端的列表和「新消息」。

谁会在什么时候来反应，都在这里排进 jobs 表（后台循环到点执行，见 app/jobs.py）：
- 她发动态 → 10–20 分钟后他来看；别人 5–40 分钟后有一次「谁赞谁评」的决定。
- 她在他那儿留言 / 回他 → 3–8 分钟后他回。
- 她回别人 → 那个人 5–50 分钟后可能回。
- 他 / 她说了话、或者有人回他们俩 → 过一阵别人可能来「看热闹」（一条最多 4 次）。
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone

from . import config, db
from .people import HER, HIM, name_of, npc

WATCH_MAX = 4


# ---------- 读 ----------
def get(mid: int) -> dict | None:
    r = db.q("SELECT * FROM moments WHERE id = ? AND deleted = 0", (mid,))
    if not r:
        return None
    m = r[0]
    m["images"] = json.loads(m["images"] or "[]")
    return m


def comment(cid: int) -> dict | None:
    r = db.q("SELECT * FROM comments WHERE id = ? AND deleted = 0", (cid,))
    return r[0] if r else None


def comments_of(mid: int) -> list[dict]:
    return db.q("SELECT * FROM comments WHERE moment_id = ? AND deleted = 0 ORDER BY id", (mid,))


def likes_of(mid: int) -> list[str]:
    return [r["who"] for r in db.q("SELECT who FROM likes WHERE moment_id = ? ORDER BY created_at", (mid,))]


# ---------- 写 ----------
def add_post(author: str, content: str, note: str | None = None, images: list | None = None,
             photo: str | None = None) -> dict:
    content = (content or "").strip()[:1000]
    if not content and not images:
        raise ValueError("写点什么")
    mid = db.x("INSERT INTO moments (author, content, note, images, photo, created_at, him_seen) VALUES (?,?,?,?,?,?,?)",
               (author, content, (note or "").strip()[:500] or None, json.dumps(images or []),
                (photo or "").strip()[:300] or None, db.now_iso(), 1 if author in (HER, HIM) else 0))
    if author == HER:
        job("him_her_post", random.uniform(10, 20), mid=mid)
    job("others_plan", random.uniform(12, 30) if author in (HER, HIM) else random.uniform(5, 40), mid=mid)
    return get(mid)


def add_comment(mid: int, author: str, content: str, reply_to: int | None = None) -> dict | None:
    m = get(mid)
    content = (content or "").strip()[:500]
    if not m or not content:
        return None
    if reply_to and not comment(reply_to):
        reply_to = None
    cid = db.x("INSERT INTO comments (moment_id, author, content, reply_to, created_at, him_seen) VALUES (?,?,?,?,?,?)",
               (mid, author, content, reply_to, db.now_iso(), 1 if author in (HER, HIM) else 0))
    target = comment(reply_to)["author"] if reply_to else m["author"]
    if author == HER:
        if target == HIM:
            job("him_her_comment", random.uniform(3, 8), cid=cid)
        elif target != HER:
            job("other_reply", random.uniform(5, 50), cid=cid, who=target)
    elif author == HIM and target not in (HER, HIM) and random.random() < 0.85:
        job("other_reply", random.uniform(10, 90), cid=cid, who=target)
    elif author not in (HER, HIM) and target not in (HER, HIM, author) and random.random() < 0.35:
        job("other_reply", random.uniform(10, 120), cid=cid, who=target)
    if author in (HER, HIM) or target in (HER, HIM):
        watch(mid)
    return comment(cid)


def like(mid: int, who: str, on: bool = True) -> None:
    if on:
        db.x("INSERT OR IGNORE INTO likes (moment_id, who, created_at) VALUES (?,?,?)", (mid, who, db.now_iso()))
    else:
        db.x("DELETE FROM likes WHERE moment_id = ? AND who = ?", (mid, who))


def delete_post(mid: int, by: str) -> bool:
    m = get(mid)
    if not m or m["author"] != by:
        return False
    db.x("UPDATE moments SET deleted = 1 WHERE id = ?", (mid,))
    return True


def delete_comment(cid: int, by: str) -> bool:
    c = comment(cid)
    if not c or c["author"] != by:
        return False
    db.x("UPDATE comments SET deleted = 1 WHERE id = ?", (cid,))
    return True


def watch(mid: int) -> None:
    """评论区有动静：过 8–60 分钟别人再刷一遍，看要不要来插一嘴（一条最多 WATCH_MAX 次，已经排着就不重复排）。"""
    n = int(db.get_kv(f"watch_{mid}") or 0)
    if n >= WATCH_MAX or pending("others_watch", mid=mid):
        return
    job("others_watch", random.uniform(8, 60), mid=mid)


# ---------- 排队 ----------
def now() -> datetime:
    return datetime.now(timezone.utc)


def job(kind: str, minutes: float, **payload) -> None:
    """minutes 是「故事里的分钟」；SPEED=60 时真的只等 minutes 秒。"""
    due = now() + timedelta(seconds=minutes * 60 / config.SPEED)
    db.x("INSERT INTO jobs (kind, due_at, payload, created_at) VALUES (?,?,?,?)",
         (kind, due.isoformat(timespec="seconds"), json.dumps(payload, ensure_ascii=False), db.now_iso()))


def pending(kind: str, **match) -> bool:
    for j in db.q("SELECT payload FROM jobs WHERE kind = ? AND status = 'todo'", (kind,)):
        p = json.loads(j["payload"])
        if all(p.get(k) == v for k, v in match.items()):
            return True
    return False


# ---------- 给前端 ----------
def feed(limit: int = 40) -> list[dict]:
    rows = db.q("SELECT * FROM moments WHERE deleted = 0 ORDER BY id DESC LIMIT ?", (limit,))
    for m in rows:
        m["images"] = json.loads(m["images"] or "[]")
        m.pop("note", None)                 # 他的备注她看不到
        m.pop("image_desc", None)
        m["likes"] = likes_of(m["id"])
        m["comments"] = [{k: c[k] for k in ("id", "author", "content", "reply_to", "created_at")}
                         for c in comments_of(m["id"])]
    return rows


def notices(limit: int = 60) -> list[dict]:
    """像微信的「新消息」：他赞她 / 在她动态下说话 / 回她，别人评论她的动态 / 回她。"""
    seen = db.get_kv("notice_seen_at") or "1970"
    rows = db.q("""SELECT c.id, c.author who, c.content, c.created_at at, c.moment_id mid, p.author pa, m.author ma
                   FROM comments c JOIN moments m ON m.id = c.moment_id
                   LEFT JOIN comments p ON p.id = c.reply_to AND p.deleted = 0
                   WHERE c.deleted = 0 AND m.deleted = 0 AND c.author != 'her'
                   AND ((m.author = 'her' AND (c.author = 'him' OR c.reply_to IS NULL)) OR p.author = 'her')
                   ORDER BY c.id DESC LIMIT ?""", (limit,))
    out = [{"kind": "comment", "who": r["who"], "content": r["content"], "at": r["at"], "mid": r["mid"]} for r in rows]
    for r in db.q("""SELECT l.who, l.created_at at, l.moment_id mid FROM likes l JOIN moments m ON m.id = l.moment_id
                     WHERE m.deleted = 0 AND m.author = 'her' AND l.who != 'her' ORDER BY l.created_at DESC LIMIT ?""", (limit,)):
        out.append({"kind": "like", "who": r["who"], "content": "", "at": r["at"], "mid": r["mid"]})
    out.sort(key=lambda n: n["at"], reverse=True)
    out = out[:limit]
    for n in out:
        m = get(n["mid"]) or {"content": "", "images": []}
        n["thumb"] = {"img": m["images"][0] if m["images"] else "", "text": m["content"][:30]}
        n["new"] = n["at"] > seen
    return out


def notices_seen() -> None:
    db.set_kv("notice_seen_at", db.now_iso())


# ---------- 写给模型看 ----------
def ago(iso: str) -> str:
    try:
        mins = int((now() - datetime.fromisoformat(iso)).total_seconds() * config.SPEED // 60)
    except ValueError:
        return ""
    return ("刚刚" if mins < 2 else f"{mins} 分钟前" if mins < 60 else f"{mins // 60} 小时前" if mins < 1440
            else f"{mins // 1440} 天前")


def as_text(m: dict, for_him: bool = False) -> str:
    """一条动态连同赞和评论写成几行字。#数字 是动态，c数字 是评论（他用暗号时要写这些编号）。"""
    rel = (npc(m["author"]) or {}).get("rel")
    t = f"#{m['id']} {name_of(m['author'])}{'（' + rel + '）' if rel else ''} · {ago(m['created_at'])}：{m['content'] or '（没写字）'}"
    if m.get("photo"):
        t += f"〔配图：{m['photo']}〕"
    if m.get("images"):
        t += f"〔配图 {len(m['images'])} 张：{m['image_desc']}〕" if m.get("image_desc") else f"〔配图 {len(m['images'])} 张〕"
    if for_him and m["author"] == HIM and m.get("note"):
        t += f"\n  （你发的时候心里想的：{m['note']}）"
    lk = likes_of(m["id"])
    if lk:
        t += "\n  ♡ " + "、".join(name_of(w) for w in lk)
    for c in comments_of(m["id"])[-10:]:
        to = comment(c["reply_to"]) if c["reply_to"] else None
        t += f"\n  c{c['id']} {name_of(c['author'])}" + (f" 回复 {name_of(to['author'])}" if to else "") + f"：{c['content']}"
    return t
