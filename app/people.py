"""朋友圈里有谁：她、他，加上 cast.txt 里的人（改了文件不用重启，下次读就是新的）。"""
from __future__ import annotations

import re

from . import config

HER, HIM = "her", "him"

_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\uFE0F\u200D]+")
_COLORS = [("亮蓝", "#3d7bd9"), ("暖杏", "#e9b98f"), ("深灰", "#5b5f66"), ("墨绿", "#2f5d50"), ("藏青", "#253f63"),
           ("酒红", "#7b1e3a"), ("纯黑", "#1c1c1e"), ("黑色", "#1c1c1e"), ("蜜桃粉", "#f2a99b"), ("亮粉", "#f0609e"),
           ("香槟金", "#c9ac6a"), ("粉", "#e9a0b4"), ("蓝", "#5b8fc9"), ("红", "#b5384f")]
_cache: dict = {"mtime": None, "cast": []}


def rate_per_week(text: str) -> float:
    """「每周 2–3 条」→ 2.5；「每天 1–2 条」→ 10.5；「几乎不发」→ 0.15。"""
    t = text or ""
    if re.search(r"几乎不|从不发|不发", t):
        return 0.15
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", t)] or [1.0]
    n = sum(nums[:2]) / len(nums[:2])
    if "天" in t:
        return n * 7
    if "月" in t:
        return n / 4.3
    if "年" in t:
        return n / 52
    return n


def parse(text: str) -> list[dict]:
    out = []
    for block in re.split(r"\n(?=【)", text):
        m = re.match(r"\s*【([^】]+)】\s*\n(.*)", block, re.S)
        if not m:
            continue
        head, body = m.group(1).strip(), m.group(2).strip()
        base = re.sub(r"[（(].*?[)）]", "", head).strip()
        alias = (re.search(r"[（(](.*?)[)）]", head) or [None, ""])[1].strip()
        fields = {}
        for line in body.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if "：" in line or ":" in line:
                k, v = re.split(r"[：:]", line, maxsplit=1)
                fields[k.strip()] = v.strip()
        av = fields.get("头像", "")
        e = _EMOJI.search(av)
        out.append({
            "id": base,
            # 英文名就接在后面显示（Fan、Yan）；中文称呼（妈妈、前任）只在设定里
            "name": f"{base} {alias}" if alias and re.fullmatch(r"[A-Za-z][A-Za-z .'-]*", alias) and alias != base else base,
            "alias": alias,
            "rel": re.split(r"[（(，,]", fields.get("关系", ""))[0].strip(),
            "emoji": e.group(0) if e else base[:1],
            "color": next((c for w, c in _COLORS if w in av), "#8a8f98"),
            "rate": rate_per_week(fields.get("发动态的频率", "")),
            "fields": fields,
            "raw": f"【{head}】\n{body}",
        })
    return out


def cast() -> list[dict]:
    try:
        mt = config.CAST_FILE.stat().st_mtime
    except FileNotFoundError:
        return []
    if _cache["mtime"] != mt:
        _cache["cast"], _cache["mtime"] = parse(config.CAST_FILE.read_text(encoding="utf-8")), mt
    return _cache["cast"]


def npc(pid: str) -> dict | None:
    return next((c for c in cast() if c["id"] == pid), None)


def name_of(pid: str) -> str:
    if pid == HER:
        return config.HER_NAME
    if pid == HIM:
        return config.HIS_NAME
    c = npc(pid)
    return c["name"] if c else pid


def find(text: str) -> str | None:
    """模型写的名字 → id（写成「Fan」「江帆」「江帆 Fan」「@Mia」都认得）。"""
    t = (text or "").strip().lstrip("@")
    if not t:
        return None
    if t in (config.HER_NAME, "她", "her"):
        return HER
    if t in (config.HIS_NAME, "他", "him"):
        return HIM
    for c in cast():
        if t in (c["id"], c["name"], c["alias"]) or c["id"] in t:
            return c["id"]
    return None


def world() -> tuple[str, str]:
    """world.txt → (大家都知道的背景, 他本人的人设)。# 开头的行是写给人看的说明，不给模型。"""
    try:
        text = config.WORLD_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "", ""
    text = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#")).strip()
    bg, _, him = text.partition("【他】")
    return bg.strip(), him.strip()


def public() -> dict:
    """给前端：每个人的名字、头像。"""
    out = {HER: {"name": config.HER_NAME, "emoji": "🌙", "color": "#8fa3c7"},
           HIM: {"name": config.HIS_NAME, "emoji": "🏛️", "color": "#3f4f63"}}
    for c in cast():
        out[c["id"]] = {"name": c["name"], "emoji": c["emoji"], "color": c["color"], "rel": c["rel"]}
    return out
