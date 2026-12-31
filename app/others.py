"""别人：cast.txt 里的人。真模型模式用便宜模型演，演示模式从 app/fake.py 里挑。"""
from __future__ import annotations

import json
import random
from datetime import datetime

from . import config, db, fake, llm, moments
from .people import HER, HIM, cast, find, name_of, npc, world

PHOTO_CHANCE = 0.3      # 别人发动态大约三成允许配图，而且只在照片是重点时配（画图花钱）
COMMON_TOPICS = [
    "今天吃了什么 / 自己做的一顿饭 / 踩雷的外卖", "天气、窗外、季节变化", "加班或下班路上的状态", "周末在干嘛 / 赖床",
    "在看的剧、电影或书", "最近循环的一首歌", "路上看到的一个小东西或街景", "跟家里人或朋友的一件小事",
    "突然的一句感慨或吐槽", "买了个小东西", "运动或者没去运动", "失眠 / 早起 / 咖啡续命",
]


def _system(ids: list[str] | None = None) -> str:
    bg, _ = world()
    people = "\n\n".join(c["raw"] for c in cast() if ids is None or c["id"] in ids)
    return ("这是一个朋友圈。大家都知道的背景：\n" + bg +
            f"\n\n下面是朋友圈里其他人的设定（{config.HIS_NAME}自己写的，里面的「我」都是指{config.HIS_NAME}）。"
            "你负责演这些人，照他们的性格、说话方式、跟谁熟不熟来。像真人发朋友圈 / 留评论那样短、自然，"
            "不要像客服，不要每个人都很热情，不要提到自己是 AI。设定里最显眼的那个梗是调味料，偶尔出现一次才好玩，"
            "大多数时候就是一个正常人在过日子。\n\n" + people)


def _pick_topic(c: dict) -> str:
    used = json.loads(db.get_kv("topics") or "{}")
    recent = used.get(c["id"], [])[-3:]
    own = [x.strip(" 。") for x in c["fields"].get("平时发什么", "").replace("，", "、").split("、") if len(x.strip(" 。")) >= 2]
    own = [x for x in own if x not in recent]
    com = [x for x in COMMON_TOPICS if x not in recent]
    topic = random.choice(own) if own and (random.random() < 0.7 or not com) else random.choice(com)
    used[c["id"]] = (used.get(c["id"], []) + [topic])[-6:]
    db.set_kv("topics", json.dumps(used, ensure_ascii=False))
    return topic


async def post(c: dict) -> dict | None:
    """这个人发一条。"""
    if config.FAKE:
        text, photo = fake.post(c["id"])
        return moments.add_post(c["id"], text, photo=photo or None)
    mine = db.q("SELECT content FROM moments WHERE author = ? AND deleted = 0 ORDER BY id DESC LIMIT 5", (c["id"],))
    couple = db.q("SELECT author, content FROM moments WHERE author IN ('him','her') AND deleted = 0 ORDER BY id DESC LIMIT 3")
    pic_ok = random.random() < PHOTO_CHANCE
    now = datetime.now().astimezone()
    user = (f"现在是 {now:%Y-%m-%d} 周{'一二三四五六日'[now.weekday()]} {now:%H:%M}。{c['name']} 要发一条朋友圈。\n"
            f"这次的题目：{_pick_topic(c)}。照这个人的性格和说话方式写（题目只是方向）。\n"
            + ("这个人最近发过的（别重复）：\n" + "\n".join("- " + m["content"] for m in mine) + "\n" if mine else "")
            + (f"{config.HIS_NAME} / {config.HER_NAME} 最近发的（刷得到，想的话可以有意无意地呼应，大多数时候不用）：\n"
               + "\n".join(f"- {name_of(m['author'])}：{m['content'][:80]}" for m in couple) + "\n" if couple else "")
            + ("这条可以配一张图，但只在照片本身就是重点时才配；吐槽、感慨不配，photo 写空字符串。\n" if pic_ok
               else "这条不配图，photo 写空字符串。\n")
            + '只输出 JSON：{"content": "正文（1–3 句，可以很短）", "photo": "配图拍的是什么（没有就空字符串）"}')
    d = await llm.cheap_json(_system([c["id"]]), user, 800)
    text = str(d.get("content") or "").strip()
    if not text:
        return None
    desc = str(d.get("photo") or "").strip()[:300] if pic_ok else ""
    imgs = []
    if desc and config.IMAGES:
        u = await llm.draw(f"真实的手机随手拍照片，自然光、普通构图、有生活感，不要文字水印：{desc}")
        imgs = [u] if u else []
    m = moments.add_post(c["id"], text, images=imgs, photo=None if imgs else (desc or None))
    if imgs:
        db.x("UPDATE moments SET image_desc = ? WHERE id = ?", (desc, m["id"]))
    return m


def _schedule(mid: int, actions: list, who: list[dict], max_n: int, lo: float, hi: float) -> int:
    ids = {c["id"] for c in who}
    liked = set(moments.likes_of(mid))
    n = 0
    for a in actions[:max_n]:
        pid = find(str(a.get("who") or ""))
        if not pid or pid in (HER, HIM) or pid not in ids:
            continue
        cm = str(a.get("comment") or "").strip()
        lk = bool(a.get("like")) and pid not in liked
        if not cm and not lk:
            continue
        try:
            delay = max(lo, min(float(a.get("delay_min") or 30), hi))
        except (TypeError, ValueError):
            delay = 30.0
        moments.job("other_act", delay, mid=mid, who=pid, like=lk, comment=cm[:300], reply_to=str(a.get("reply_to") or ""))
        n += 1
    return n


async def plan(mid: int) -> int:
    """一条新动态：谁点赞、谁评论、隔多久（一次决定全部）。"""
    m = moments.get(mid)
    if not m:
        return 0
    who = [c for c in cast() if c["id"] != m["author"]]
    if config.FAKE:
        return _schedule(mid, fake.plan(m, who), who, 8, 2, 600)
    user = (f"刚刷到这条：\n{moments.as_text(m)}\n\n"
            "照每个人的互动习惯和跟发的人熟不熟，决定谁点赞、谁评论。大多数人什么都不做；只点赞不说话很正常；"
            "说过「从不评论」「几乎不点赞」的人基本不出现。评论可以回复别人的评论（reply_to 写那个人的名字）。"
            "delay_min 是隔多少分钟才刷到（3–300）。\n"
            f"可选的人：{'、'.join(c['id'] for c in who)}\n"
            '只输出 JSON：{"actions": [{"who": "名字", "like": true, "comment": "评论或空字符串", "reply_to": "名字或空", "delay_min": 30}]}')
    d = await llm.cheap_json(_system([c["id"] for c in who]), user, 2000)
    return _schedule(mid, d.get("actions") or [], who, 8, 2, 600)


async def watch(mid: int) -> int:
    """评论区有新动静：谁来插一嘴、点赞看热闹。"""
    m = moments.get(mid)
    if not m:
        return 0
    db.set_kv(f"watch_{mid}", str(int(db.get_kv(f"watch_{mid}") or 0) + 1))
    who = [c for c in cast() if c["id"] != m["author"]]
    if config.FAKE:
        said = {c["author"] for c in moments.comments_of(mid)}
        acts = [a for a in fake.plan(m, who) if a["comment"] and a["who"] not in said][:1]   # 演示：最多一个还没说过话的人来插一句
        return _schedule(mid, acts, who, 1, 3, 300)
    user = (f"刷到这条，评论区最近有新动静：\n{moments.as_text(m)}\n\n"
            "照每个人的性格、跟发的人 / 评论的人熟不熟，决定谁会来插一嘴或者点赞看热闹。大多数人只看不说；"
            "已经说过话的人可以接着说。评论可以回复某个人（reply_to 写名字）。别重复别人说过的话。delay_min 5–180。\n"
            f"可选的人：{'、'.join(c['id'] for c in who)}\n"
            '只输出 JSON：{"actions": [{"who": "名字", "like": false, "comment": "评论或空字符串", "reply_to": "名字或空", "delay_min": 30}]}')
    d = await llm.cheap_json(_system([c["id"] for c in who]), user, 1500)
    return _schedule(mid, d.get("actions") or [], who, 5, 3, 300)


def act(p: dict) -> None:
    """到点了：真的点赞 / 评论。"""
    m = moments.get(int(p["mid"]))
    if not m:
        return
    if p.get("like"):
        moments.like(m["id"], p["who"])
    if p.get("comment") and not any(c["author"] == p["who"] and c["content"] == p["comment"]
                                    for c in moments.comments_of(m["id"])):     # 同一个人同一句话不说两遍
        rt = None
        target = find(p.get("reply_to") or "")
        if target and target != p["who"]:
            theirs = [c for c in moments.comments_of(m["id"]) if c["author"] == target]
            rt = theirs[-1]["id"] if theirs else None
        moments.add_comment(m["id"], p["who"], p["comment"], rt)


async def reply(p: dict) -> None:
    """有人对这个人说话了：回不回、回什么。同一串来回最多 5 次。"""
    c0 = moments.comment(int(p["cid"]))
    who = npc(p.get("who") or "")
    if not c0 or not who:
        return
    m = moments.get(c0["moment_id"])
    if not m:
        return
    pair = {c0["author"], who["id"]}
    if sum(1 for c in moments.comments_of(m["id"]) if c["author"] == who["id"] and c["author"] in pair) >= 5:
        return
    if config.FAKE:
        r = fake.reply(who["id"])
    else:
        d = await llm.cheap_json(_system([who["id"]]),
                                 f"{moments.as_text(m)}\n\n{name_of(c0['author'])} 刚才（c{c0['id']}）对 {who['name']} 说："
                                 f"{c0['content']}\n{who['name']} 要不要回？照性格来，可以不回。回就短一点。\n"
                                 '只输出 JSON：{"reply": "回复内容；不回就空字符串"}', 600)
        r = str(d.get("reply") or "").strip()
    if r:
        moments.add_comment(m["id"], who["id"], r[:300], c0["id"])
