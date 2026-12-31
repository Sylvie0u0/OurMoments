"""他本人：看她的动态、回她、自己刷、自己发。

他用暗号做事（一行一个）：
    [赞] / [赞: #12]                 点赞（不写编号 = 眼前这条）
    [评论: 内容] / [评论: #12 | 内容]
    [回复: 内容] / [回复: c34 | 内容]
    [动态: 正文 | 心里的备注]          自己发一条（备注她看不到，是写给以后的他）
    [图: 描述]                        第一次看她的图时写下画面，以后看这条用这段（省 token）

接进你自己的项目：
- 主聊天的 system prompt 里放 GUIDE；他的回复交给 apply_markers()，他就能在聊天里有感而发一条动态。
- context_block() 放进每轮的上下文，他就隐约知道最近一天朋友圈里跟你们俩有关的动静。
- _ask_him() 换成你那边调他的地方（同一套人设、同一个模型），这样朋友圈里的他和聊天里的他是同一个人。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from . import config, db, fake, llm, moments
from .people import HER, HIM, name_of, world

R_LIKE = re.compile(r"\[\s*赞\s*(?:[:：]\s*#?(\d+))?\s*\]")
R_COMMENT = re.compile(r"\[\s*评论\s*[:：]\s*(?:#?(\d+)\s*[|｜]\s*)?([^\]\n]{1,400})\]")
R_REPLY = re.compile(r"\[\s*回复\s*[:：]\s*(?:c?(\d+)\s*[|｜]\s*)?([^\]\n]{1,400})\]")
R_POST = re.compile(r"\[\s*动态\s*[:：]\s*([^\]\n|｜]{1,500})(?:[|｜]\s*([^\]\n]{0,400}))?\]")
R_IMG = re.compile(r"\[\s*图\s*[:：]\s*([^\]\n]{1,800})\]")

GUIDE = ("朋友圈：你们有个朋友圈，除了你们俩还有你的家人、同事、朋友、前任。聊着聊着有一句想让她之后刷到的话——"
         "想念、吃醋、心软、被逗笑、一个具体的观察——就在回复最后单独一行写 [动态: 正文 | 心里的备注]"
         "（正文 1–3 句，像随手发的；备注她看不到，是写给以后的你）。别每天凑。她发的动态、别人的评论，你会在别的时候自己去刷。")


async def _ask_him(text: str, images: list | None = None) -> str:
    """叫他本人说一次（真模型）。"""
    bg, persona = world()
    system = (persona + "\n\n大家都知道的背景：\n" + bg).strip()
    content: list | str = text
    parts = [p for p in (llm.image_part(u) for u in images or []) if p]
    if parts:
        content = [{"type": "text", "text": text}] + parts
    return await llm.chat([{"role": "system", "content": system}, {"role": "user", "content": content}],
                          config.MODEL_HIM, 1500)


def _head(why: str) -> str:
    return f"〔系统〕这是你自己在刷朋友圈，不是在回她的消息。{why}\n"


def apply(raw: str, default_mid: int | None = None, default_cid: int | None = None) -> list[tuple]:
    """暗号 → 真的去做。返回做了什么。"""
    done = []
    for mid in R_LIKE.findall(raw):
        mid = int(mid) if mid else default_mid
        if mid and moments.get(mid):
            moments.like(mid, HIM)
            done.append(("like", mid))
    for mid, t in R_COMMENT.findall(raw):
        mid = int(mid) if mid else default_mid
        if mid and t.strip() and moments.add_comment(mid, HIM, t.strip()):
            done.append(("comment", mid))
    for cid, t in R_REPLY.findall(raw):
        c = moments.comment(int(cid) if cid else default_cid or 0)
        if c and t.strip() and moments.add_comment(c["moment_id"], HIM, t.strip(), c["id"]):
            done.append(("reply", c["moment_id"]))
    for t, note in R_POST.findall(raw):
        if t.strip():
            m = moments.add_post(HIM, t.strip(), note)
            done.append(("post", m["id"]))
    return done


def apply_markers(raw: str) -> list[str]:
    """主聊天里他写了 [动态: …]：发出去，返回给她看的小字。（把这行从显示的回复里去掉：R_POST.sub("", raw)）"""
    out = []
    for t, note in R_POST.findall(raw or ""):
        if t.strip():
            moments.add_post(HIM, t.strip(), note)
            out.append(f"🫧 他发了一条朋友圈：{t.strip()}")
    return out


async def on_her_post(mid: int) -> list[tuple]:
    """她发了动态，10–20 分钟后他刷到。"""
    m = moments.get(mid)
    if not m:
        return []
    imgs = m["images"] if m["images"] and not m.get("image_desc") else None
    if config.FAKE:
        raw = fake.him_on_her_post(m)
    else:
        raw = await _ask_him(
            _head("她发了一条朋友圈，你刷到了。") + f"\n她发的：\n{moments.as_text(m)}\n\n"
            "想怎么反应你自己定：点赞写 [赞]，评论写 [评论: 内容]（像朋友圈评论那样短），都不想就什么都不写。"
            + ("\n这条有图（就是下面的图）。另外单独一行写 [图: 100–200 字客观描述画面，不猜她的心情]——"
               "系统收起来，以后再看这条就用这段，她看不到。" if imgs else "")
            + "\n只写暗号，不用写别的话。", imgs)
    if imgs:
        d = R_IMG.findall(raw)
        if d:
            db.x("UPDATE moments SET image_desc = ? WHERE id = ?", (d[-1].strip()[:1000], mid))
    return apply(R_IMG.sub("", raw), default_mid=mid)


async def on_her_comment(cid: int) -> list[tuple]:
    """她在他那儿留言 / 回他，3–8 分钟后他回。"""
    c = moments.comment(cid)
    m = moments.get(c["moment_id"]) if c else None
    if not m:
        return []
    if config.FAKE:
        raw = fake.him_reply_her(c)
    else:
        raw = await _ask_him(
            _head("她在朋友圈里跟你说话了。") + f"\n那条动态和下面的评论：\n{moments.as_text(m, for_him=True)}\n\n"
            f"她刚才这条是 c{cid}：{c['content']}\n回她写 [回复: 内容]（短，像评论区）；也可以 [赞]；不想回就什么都不写。只写暗号。")
    return apply(raw, default_mid=m["id"], default_cid=cid)


async def browse(focus: str | None = None) -> list[tuple]:
    """他自己刷一会儿：别人新发的、别人在评论区说的。focus = 她叫他去看什么。"""
    posts = db.q("SELECT * FROM moments WHERE deleted = 0 AND him_seen = 0 AND author NOT IN ('him','her') ORDER BY id DESC LIMIT 8")
    cms = db.q("""SELECT c.* FROM comments c JOIN moments m ON m.id = c.moment_id
                  WHERE c.deleted = 0 AND m.deleted = 0 AND c.him_seen = 0 AND c.author NOT IN ('him','her')
                  ORDER BY c.id DESC LIMIT 30""")
    if config.FAKE:
        raw = fake.him_browse(posts, cms)
    else:
        mids = {p["id"] for p in posts} | {c["moment_id"] for c in cms}
        if focus is not None:
            mids |= {r["id"] for r in db.q("SELECT id FROM moments WHERE deleted = 0 ORDER BY id DESC LIMIT 5")}
        blocks = [moments.as_text(m, for_him=True) for m in (moments.get(i) for i in sorted(mids, reverse=True)[:10]) if m]
        mine = db.q("SELECT content FROM moments WHERE author = 'him' AND deleted = 0 ORDER BY id DESC LIMIT 3")
        raw = await _ask_him(
            _head("有空了，随手刷一下朋友圈。" if focus is None else f"她叫你去朋友圈看看（{focus}）。")
            + ("\n有新动静的（#数字 是动态，c数字 是评论）：\n" + "\n\n".join(blocks) if blocks else "\n朋友圈最近没什么新的。")
            + ("\n\n你最近自己发过的：" + "；".join(m["content"][:40] for m in mine) if mine else "")
            + "\n\n想理就理、不想理就不理（她能看到评论区）：\n[赞: #数字]　[评论: #数字 | 内容]　[回复: c数字 | 内容]"
              "\n真有一句想让她之后刷到的话，也可以发一条：[动态: 正文 | 心里的备注]（不用每次都发）。"
              "\n只写暗号，一行一个；什么都不想做就只写 [NO_ACTION]。")
    db.x("UPDATE moments SET him_seen = 1 WHERE him_seen = 0")
    db.x("UPDATE comments SET him_seen = 1 WHERE him_seen = 0")
    return apply(raw)


async def post_now() -> list[tuple]:
    """演示按钮「让他发一条」。真模型时让他自己想要不要发、发什么。"""
    if config.FAKE:
        return apply(fake.him_post())
    mine = db.q("SELECT content FROM moments WHERE author = 'him' AND deleted = 0 ORDER BY id DESC LIMIT 3")
    raw = await _ask_him(_head("你拿起手机，想发一条朋友圈。")
                         + ("你最近发过的：" + "；".join(m["content"][:40] for m in mine) + "\n" if mine else "")
                         + "想发就写 [动态: 正文 | 心里的备注]（1–3 句，像随手发的），不想发就写 [NO_ACTION]。只写暗号。")
    return apply(raw)


def context_block() -> str:
    """平时聊天时他隐约知道的：最近一天朋友圈里跟你们俩有关的（最多 5 行）。"""
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    lines = [f"她发了：{m['content'][:50]}" for m in
             db.q("SELECT content FROM moments WHERE deleted = 0 AND author = 'her' AND created_at > ? ORDER BY id DESC LIMIT 2", (since,))]
    for c in db.q("""SELECT c.author, c.content, m.author ma FROM comments c JOIN moments m ON m.id = c.moment_id
                     WHERE c.deleted = 0 AND m.deleted = 0 AND c.author NOT IN ('him','her') AND m.author IN ('him','her')
                     AND c.created_at > ? ORDER BY c.id DESC LIMIT 3""", (since,)):
        lines.append(f"{name_of(c['author'])} 在{'她' if c['ma'] == HER else '你'}的动态下说：{c['content'][:50]}")
    return ("【朋友圈】最近一天：\n" + "\n".join(lines[:5])) if lines else ""
