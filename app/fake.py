"""演示模式：不调模型，从这些写好的句子里挑。只认默认 cast.txt 里的人；你改了设定，演示模式会用通用的句子。

真模型模式（.env 里填了 OPENROUTER_API_KEY）这里完全不会用到。
"""
from __future__ import annotations

import random
import re

from .people import HER, HIM

POSTS = {
    "林芳": [("阳台的月季开了🌹🌹🌹 养了三年终于开这么好！！", "阳台上一盆开得很满的粉色月季，早上的光"),
           ("今天跳舞领舞了哈哈哈😄😄 腰有点酸", ""),
           ("给儿子包了饺子，冻在冰箱里，周末来拿啊！！", "一盘排得整整齐齐的生饺子"),
           ("天冷了大家多穿点，喝点姜茶🫚", "")],
    "江帆": [("凌晨两点，策划案第七版。我是谁我在哪", ""),
           ("老板说这个需求很简单。笑死，简单你来", ""),
           ("今天的外卖：麻辣烫加了三份宽粉，人生圆满", "一碗红油麻辣烫，宽粉堆得很高")],
    "周砚": [("工地。", "傍晚的工地，塔吊的剪影"),
           ("模型做完了，三点。", "")],
    "Mia": [("加班的夜景也挺好看的嘛～(｡•̀ᴗ-)✧", "事务所落地窗外的城市夜景"),
            ("新开的咖啡店！拉花是小熊🐻", "一杯小熊拉花的拿铁"),
            ("周末看了个展，脑子被洗了一遍～", "")],
    "Vivian": [("Back in Shanghai.", "机场的落地窗，灰色的天"),
               ("。", ""),
               ("Leg day.", "")],
    "老孟": [("今儿店里整了一百串，老铁们来啊！", "烤架上一排滋滋冒油的羊肉串"),
           ("钓了一上午，空军。整瓶啤酒压压惊", ""),
           ("闺女会叫爸爸了！！必须的晒一下", "")],
}
GENERIC_POSTS = [("今天好累，早点睡。", ""), ("天气真好。", "窗外的蓝天和一棵树"), ("又是加班的一天。", "")]

# 别人评论：按「评论的人」→ 按「发动态的人」挑
COMMENTS = {
    "林芳": {HER: ["满满真好看😍😍 有空来家里吃饭！", "孩子多吃点，别累着❤️"], HIM: ["儿子注意身体！！别老熬夜", "👍👍👍"],
           "*": ["真好👍", "哈哈哈哈"]},
    "江帆": {HER: ["嫂子说得对", "嫂子我哥今天又惹你了？"], HIM: ["？我哥又在装", "笑死"], "*": ["笑死", "？"]},
    "周砚": {HIM: ["明早八点工地。"], "*": ["嗯。"]},
    "Mia": {HIM: ["哇～江工也会发朋友圈呀(*´▽`*)", "这个角度好好看～"], HER: ["好可爱～"], "*": ["好看～"]},
    "老孟": {HER: ["弟妹好！啥时候来店里整点串"], HIM: ["老铁啥时候办事儿？我随份子必须的", "来店里整点"],
           "*": ["必须的👍"]},
}
GENERIC_COMMENTS = ["哈哈", "好看", "👍"]
REPLIES = {"林芳": ["好好好😊", "妈妈知道啦"], "江帆": ["行行行", "我闭嘴"], "Mia": ["嘿嘿～"], "老孟": ["必须的！"],
           "周砚": ["嗯。"]}


def post(pid: str) -> tuple[str, str]:
    return random.choice(POSTS.get(pid) or GENERIC_POSTS)


def plan(m: dict, who: list[dict]) -> list[dict]:
    """谁赞谁评：Vivian 基本不出现，周砚很少说话，妈妈对儿子必赞……其余随机一点。"""
    acts = []
    for c in who:
        pid = c["id"]
        p_like, p_cm = 0.35, 0.2
        if pid == "林芳" and m["author"] in (HIM, HER):
            p_like, p_cm = 1.0, 0.8
        elif pid == "Mia" and m["author"] == HIM:
            p_like, p_cm = 0.9, 0.4
        elif pid == "Vivian":
            p_like, p_cm = 0.08, 0.0
        elif pid == "周砚":
            p_like, p_cm = 0.2, 0.1
        lk, cm = random.random() < p_like, ""
        if random.random() < p_cm:
            table = COMMENTS.get(pid, {})
            cm = random.choice(table.get(m["author"]) or table.get("*") or GENERIC_COMMENTS)
        if lk or cm:
            acts.append({"who": pid, "like": lk, "comment": cm, "reply_to": "", "delay_min": random.uniform(3, 120)})
    return acts


def reply(pid: str) -> str:
    return random.choice(REPLIES.get(pid, ["嗯嗯"])) if random.random() < 0.7 else ""


# ---------- 他 ----------
def him_on_her_post(m: dict) -> str:
    t = m["content"]
    out = ["[赞]"]
    if re.search(r"累|困|熬夜|加班|ddl|due", t, re.I):
        out.append("[评论: 早点睡。明天我去接你]")
    elif re.search(r"饿|吃|饭|奶茶|咖啡", t):
        out.append("[评论: 给我留一口]")
    elif m["images"]:
        out.append("[评论: 好看]")
        out.append("[图: 她发的照片]")
    elif random.random() < 0.5:
        out.append("[评论: 嗯]")
    return "\n".join(out)


def him_reply_her(c: dict) -> str:
    t = c["content"]
    if re.search(r"哼|讨厌|不理你", t):
        return "[回复: 错了。晚上给你带吃的]"
    if "?" in t or "？" in t:
        return "[回复: 回家跟你说]"
    return random.choice(["[回复: 嗯]", "[回复: 知道了]", "[赞]\n[回复: 乖]"])


def him_browse(posts: list[dict], comments: list[dict]) -> str:
    out = []
    for m in posts[:4]:
        if m["author"] == "林芳":
            out.append(f"[赞: #{m['id']}]")
            out.append(f"[评论: #{m['id']} | 周末回去]")
        elif m["author"] == "老孟" and random.random() < 0.6:
            out.append(f"[评论: #{m['id']} | 过年回去找你]")
        elif m["author"] not in ("Vivian", "Mia") and random.random() < 0.3:
            out.append(f"[赞: #{m['id']}]")
    for c in comments[:3]:
        if c["author"] == "江帆":
            out.append(f"[回复: c{c['id']} | 闭嘴]")
        elif c["author"] == "林芳":
            out.append(f"[回复: c{c['id']} | 知道了妈]")
    return "\n".join(out) or "[NO_ACTION]"


def him_post() -> str:
    return random.choice([
        "[动态: 下班路上，月亮很圆。 | 想发给她看，又想让她自己刷到]",
        "[动态: 有人说想吃楼下那家馄饨。明天早上去排。 | 她昨天随口说的]",
        "[动态: 图纸改到第九版。 | 累，但不想在聊天里跟她抱怨]",
    ])
