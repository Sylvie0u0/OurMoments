"""跑法：python tests/test_moments.py   （不连网：演示模式 + 假装的模型）"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import random
import sys
import tempfile
from pathlib import Path

os.environ.update(DATA_DIR=tempfile.mkdtemp(), AUTO="0", OPENROUTER_API_KEY="", SPEED="1", QUIET="")   # QUIET 关掉：不然 CI 刚好在安静时段跑，别人的动作会被跳过
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from PIL import Image  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from app import config, db, him, jobs, llm, moments, others, people  # noqa: E402
from app.main import app  # noqa: E402

run = asyncio.run


def fresh():
    db.init()
    db.wipe()


def jobs_of(kind):
    return [json.loads(j["payload"]) for j in db.q("SELECT payload FROM jobs WHERE kind = ? AND status = 'todo'", (kind,))]


def due_now():
    db.x("UPDATE jobs SET due_at = ? WHERE status = 'todo'", (moments.now().isoformat(timespec="seconds"),))


# ---------- 设定 ----------
def test_cast_parsing():
    cs = people.cast()
    assert [c["id"] for c in cs] == ["林芳", "江帆", "周砚", "Mia", "Vivian", "老孟"]
    fan = people.npc("江帆")
    assert fan["name"] == "江帆 Fan" and fan["emoji"] == "🎮" and fan["color"] == "#3d7bd9" and fan["rel"] == "我弟"
    assert people.npc("林芳")["name"] == "林芳" and people.npc("林芳")["rate"] == 10.5        # 每天 1–2 条
    assert abs(people.npc("周砚")["rate"] - 1.5 / 4.3) < 1e-9 and people.rate_per_week("几乎不发") == 0.15
    assert people.find("Fan") == people.find("@江帆") == "江帆" and people.find(config.HIS_NAME) == "him"
    bg, persona = people.world()
    assert "江屿" in bg and persona.startswith("你是江屿") and "#" not in bg


# ---------- 排队 ----------
def test_her_post_schedules_him_and_others():
    fresh()
    m = moments.add_post("her", "今天好累")
    assert jobs_of("him_her_post") == [{"mid": m["id"]}] and jobs_of("others_plan") == [{"mid": m["id"]}]
    p = moments.add_post("林芳", "花开了")
    assert p["him_seen"] == 0 and len(jobs_of("him_her_post")) == 1        # 别人发的他不会专门来看


def test_comment_routing():
    fresh()
    mine = moments.add_post("him", "下班")
    c = moments.add_comment(mine["id"], "her", "接我")
    assert jobs_of("him_her_comment") == [{"cid": c["id"]}]
    assert jobs_of("others_watch") == [{"mid": mine["id"]}]
    moments.add_comment(mine["id"], "her", "快点")                       # 已经排着看热闹：不重复排
    assert len(jobs_of("others_watch")) == 1
    mom = moments.add_post("林芳", "饺子")
    c2 = moments.add_comment(mom["id"], "her", "阿姨我也想吃")
    assert {"cid": c2["id"], "who": "林芳"} in jobs_of("other_reply")


def test_only_delete_own():
    fresh()
    m = moments.add_post("林芳", "花")
    assert not moments.delete_post(m["id"], "her")
    c = moments.add_comment(m["id"], "her", "好看")
    assert moments.delete_comment(c["id"], "her") and moments.comments_of(m["id"]) == []


def test_feed_hides_his_note():
    fresh()
    moments.add_post("him", "月亮很圆", note="想让她看到")
    f = moments.feed()[0]
    assert "note" not in f and f["content"] == "月亮很圆"
    assert "想让她看到" in moments.as_text(moments.get(f["id"]), for_him=True)
    assert "想让她看到" not in moments.as_text(moments.get(f["id"]))


# ---------- 他的暗号 ----------
def test_markers():
    fresh()
    m = moments.add_post("林芳", "饺子")
    c = moments.add_comment(m["id"], "江帆", "妈我也要")
    done = him.apply(f"[赞: #{m['id']}]\n[评论: #{m['id']} | 周末回去]\n[回复: c{c['id']} | 闭嘴]\n[动态: 月亮 | 想她]")
    assert [d[0] for d in done] == ["like", "comment", "reply", "post"]
    cms = moments.comments_of(m["id"])
    assert cms[-1]["reply_to"] == c["id"] and moments.likes_of(m["id"]) == ["him"]
    assert him.apply("[赞]", default_mid=m["id"]) == [("like", m["id"])]
    assert him.apply("[评论: #9999 | 没这条]") == [] and him.apply("随便说说") == []
    assert him.apply_markers("好的\n[动态: 今天好冷 | 她感冒了]") == ["🫧 他发了一条朋友圈：今天好冷"]


# ---------- 演示模式整条线 ----------
def test_demo_flow():
    fresh()
    random.seed(1)
    m = moments.add_post("her", "今天好累，熬夜写作业")
    due_now()
    run(jobs.tick_jobs(50))                                   # 他来看 + 别人决定谁赞谁评
    assert "him" in moments.likes_of(m["id"])
    his = [c for c in moments.comments_of(m["id"]) if c["author"] == "him"]
    assert his and "早点睡" in his[0]["content"]
    assert jobs_of("other_act")                              # 妈妈一定会来
    due_now()
    run(jobs.tick_jobs(50))
    assert "林芳" in moments.likes_of(m["id"])
    n = moments.notices()
    assert any(x["who"] == "him" for x in n) and all(x["new"] for x in n)
    moments.notices_seen()
    assert not any(x["new"] for x in moments.notices())


def test_same_line_not_twice():
    fresh()
    m = moments.add_post("her", "嗨")
    for _ in range(3):
        others.act({"mid": m["id"], "who": "林芳", "like": True, "comment": "好", "reply_to": ""})
    assert len(moments.comments_of(m["id"])) == 1 and moments.likes_of(m["id"]) == ["林芳"]


def test_quiet_hours():
    from datetime import datetime
    config.QUIET = "01:00-07:00"
    assert jobs.quiet(datetime(2026, 1, 1, 3, 0)) and not jobs.quiet(datetime(2026, 1, 1, 9, 0))
    config.QUIET = "23:00-07:00"
    assert jobs.quiet(datetime(2026, 1, 1, 23, 30)) and jobs.quiet(datetime(2026, 1, 1, 6, 0))
    config.QUIET = ""
    assert not jobs.quiet()


def test_browse_times():
    from datetime import datetime
    fresh()
    config.BROWSE_TIMES = "08:30,12:30"
    t = datetime(2026, 1, 1, 9, 0).astimezone()
    assert jobs.due_browse(t) == "2026-01-01 08:30" and jobs.due_browse(t) is None      # 一次只刷一回
    assert jobs.due_browse(datetime(2026, 1, 1, 15, 0).astimezone()) is None           # 12:30 错过两小时以上


def test_speed():
    fresh()
    config.SPEED = 60
    try:
        moments.job("x", 10)
        from datetime import datetime
        due = datetime.fromisoformat(db.q("SELECT due_at FROM jobs")[0]["due_at"])
        assert 5 <= (due - moments.now()).total_seconds() <= 11                         # 10 分钟 → 10 秒
    finally:
        config.SPEED = 1


# ---------- 真模型模式（假装的模型） ----------
def test_real_mode_with_mock_model():
    fresh()
    calls = []

    async def fake_chat(messages, model, max_tokens=1200, transport=None):
        calls.append((model, messages))
        u = messages[-1]["content"]
        u = u if isinstance(u, str) else u[0]["text"]
        if "要发一条朋友圈" in u:
            return '```json\n{"content": "加班到十点，楼下馄饨还开着。", "photo": "",}\n```'
        if "刚刷到这条" in u:
            return json.dumps({"actions": [{"who": "Fan", "like": True, "comment": "嫂子发的必须赞", "reply_to": "", "delay_min": 5},
                                            {"who": "不存在的人", "like": True, "comment": "", "delay_min": 1},
                                            {"who": config.HIS_NAME, "like": True, "comment": "", "delay_min": 1}]}, ensure_ascii=False)
        if "她发了一条朋友圈" in u:
            assert isinstance(messages[-1]["content"], list)            # 有图：图一起给他
            return "[赞]\n[评论: 好看]\n[图: 一杯拿铁放在木桌上，旁边是一本打开的书。]"
        return "[NO_ACTION]"

    old = (config.FAKE, llm.chat)
    config.FAKE, llm.chat = False, fake_chat
    try:
        p = run(others.post(people.npc("周砚")))
        assert p["content"].startswith("加班到十点")
        out = io.BytesIO()
        Image.new("RGB", (800, 600), (200, 160, 120)).save(out, "JPEG")
        url = llm.save_image(out.getvalue())
        m = moments.add_post("her", "下午茶", images=[url])
        assert run(others.plan(m["id"])) == 1                     # 不存在的人、他自己都不算
        assert jobs_of("other_act")[0]["who"] == "江帆"
        run(him.on_her_post(m["id"]))
        assert moments.get(m["id"])["image_desc"].startswith("一杯拿铁")
        assert "him" in moments.likes_of(m["id"]) and "[图" not in moments.comments_of(m["id"])[0]["content"]
        assert calls[0][0] == config.MODEL_CHEAP and calls[-1][0] == config.MODEL_HIM
        assert "你是江屿" in calls[-1][1][0]["content"]               # 他用的是他自己的人设
    finally:
        config.FAKE, llm.chat = old


def test_llm_parse_json():
    assert llm.parse_json('好的：```json\n{"a": [1, 2,],}\n```') == {"a": [1, 2]}
    assert llm.parse_json("不是 JSON") == {}


def test_llm_chat_http():
    def h(req):
        assert req.headers["authorization"] == "Bearer k"
        return httpx.Response(200, json={"choices": [{"message": {"content": " 嗯 "}}]})
    old = config.API_KEY
    config.API_KEY = "k"
    try:
        assert run(llm.chat([{"role": "user", "content": "hi"}], "m", transport=httpx.MockTransport(h))) == "嗯"
        try:
            run(llm.chat([], "m", transport=httpx.MockTransport(lambda r: httpx.Response(401, text="bad key"))))
            raise AssertionError("应该报错")
        except RuntimeError as e:
            assert "401" in str(e)
    finally:
        config.API_KEY = old


# ---------- 接口 ----------
def test_api():
    with TestClient(app) as c:
        db.wipe()
        out = io.BytesIO()
        Image.new("RGB", (3000, 2000), (90, 120, 200)).save(out, "JPEG")
        data = "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
        s = c.post("/api/post", json={"content": "看海", "images": [data]}).json()
        m = s["feed"][0]
        assert m["author"] == "her" and len(m["images"]) == 1
        assert max(Image.open(config.DATA / m["images"][0].lstrip("/")).size) == 1600
        assert c.post("/api/post", json={"content": " "}).status_code == 400
        assert c.post("/api/like", json={"mid": m["id"], "on": True}).json()["feed"][0]["likes"] == ["her"]
        s = c.post("/api/comment", json={"mid": m["id"], "content": "风好大"}).json()
        assert s["feed"][0]["comments"][0]["content"] == "风好大"
        s = c.post("/api/demo/others_post").json()
        assert len(s["feed"]) == 2 and s["demo"] is True
        s = c.post("/api/demo/fast_forward").json()
        assert s["pending"] == 0 or all(j for j in jobs_of("other_reply"))
        assert c.post("/api/demo/nope").status_code == 404
        assert set(s["people"]) >= {"her", "him", "林芳"}
        assert c.post("/api/reset").json()["feed"] == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("全部通过 ✓")
