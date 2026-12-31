"use strict";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let S = { feed: [], people: {} };
let speed = 1;

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || `出错了（${r.status}）`);
  return d;
}

const who = (id) => S.people[id] || { name: id, emoji: "?", color: "#8a8f98" };
const av = (id, cls = "") => { const p = who(id); return `<i class="av ${cls}" style="background:${p.color}">${esc(p.emoji)}</i>`; };
const nm = (id) => esc(who(id).name);

function ago(iso) {
  const m = Math.floor((Date.now() - new Date(iso)) * speed / 60000);
  if (m < 1) return "刚刚";
  if (m < 60) return `${m}分钟前`;
  if (m < 1440) return `${Math.floor(m / 60)}小时前`;
  return `${Math.floor(m / 1440)}天前`;
}

function imgs(list) {
  if (!list.length) return "";
  return `<div class="imgs n${list.length}">${list.map((u) => `<img src="${esc(u)}" data-full alt="">`).join("")}</div>`;
}

function postHTML(m) {
  const liked = m.likes.includes("her");
  const byId = Object.fromEntries(m.comments.map((c) => [c.id, c]));
  const cms = m.comments.map((c) => {
    const to = c.reply_to && byId[c.reply_to];
    return `<div class="cm" data-cid="${c.id}" data-mid="${m.id}" data-author="${esc(c.author)}"><b>${nm(c.author)}</b>${to ? ` 回复 <b>${nm(to.author)}</b>` : ""}：${esc(c.content)}</div>`;
  }).join("");
  const box = m.likes.length || m.comments.length
    ? `<div class="box">${m.likes.length ? `<div class="likes">♡ ${m.likes.map(nm).join("，")}</div>` : ""}${cms ? `<div class="cms">${cms}</div>` : ""}</div>` : "";
  return `<article class="post" data-mid="${m.id}">${av(m.author)}<div class="col">
    <div class="name">${nm(m.author)}</div>
    ${m.content ? `<div class="text">${esc(m.content)}</div>` : ""}
    ${imgs(m.images)}
    ${!m.images.length && m.photo ? `<div class="photo">${esc(m.photo)}</div>` : ""}
    <div class="meta"><span>${ago(m.created_at)}</span>${m.author === "her" ? `<button type="button" class="del" data-del="${m.id}">删除</button>` : ""}
      <button type="button" class="dots" data-dots="${m.id}" data-liked="${liked ? 1 : 0}">··</button></div>
    ${box}</div></article>`;
}

let lastKey = "";
function render(s) {
  S = s;
  speed = s.speed || 1;
  $("#me-name").textContent = who("her").name;
  $("#me-av").outerHTML = `<i class="av big" id="me-av" style="background:${who("her").color}">${esc(who("her").emoji)}</i>`;
  if (s.cover) $("#cover").style.backgroundImage = `url("${s.cover}")`;
  const nb = $("#newbubble");
  nb.hidden = !s.new;
  if (s.new) nb.innerHTML = `${av(s.new_from)}<span>${s.new} 条新消息</span>`;
  $("#demo-mode").textContent = s.demo ? `演示模式 · 假数据 · 速度 ×${speed}` : `真模型 · 速度 ×${speed}`;
  $("#ff").textContent = `快进（排着 ${s.pending} 件）`;
  const key = JSON.stringify(s.feed);
  if (key !== lastKey) {
    lastKey = key;
    $("#feed").innerHTML = s.feed.map(postHTML).join("") || `<div class="empty">还没有动态。点右上角 📷 发一条，或者打开右下角 ⚙︎ 叫别人发。</div>`;
  } else {
    document.querySelectorAll(".post").forEach((el) => {       // 时间跟着走
      const m = s.feed.find((x) => x.id == el.dataset.mid);
      if (m) el.querySelector(".meta span").textContent = ago(m.created_at);
    });
  }
}

async function refresh() { try { render(await api("/api/state")); } catch {} }
async function act(path, body) { try { render(await api(path, body)); } catch (e) { alert(e.message); } }

// ---------- 顶栏随滚动变色 ----------
addEventListener("scroll", () => $("#bar").classList.toggle("solid", scrollY > 230), { passive: true });

// ---------- ·· 弹出 / 赞 / 评论 ----------
let popMid = null, replyTo = null, replyMid = null;
function closePop() { $("#pop").hidden = true; popMid = null; }
function openInput(mid, cid, name) {
  replyMid = mid; replyTo = cid;
  $("#inputbar").hidden = false;
  $("#cinput").placeholder = name ? `回复${name}：` : "评论";
  $("#cinput").focus();
}
document.addEventListener("click", (e) => {
  const dots = e.target.closest("[data-dots]");
  if (dots) {
    const r = dots.getBoundingClientRect(), pop = $("#pop");
    popMid = +dots.dataset.dots;
    pop.querySelector('[data-act="like"]').textContent = dots.dataset.liked === "1" ? "♡ 取消" : "♡ 赞";
    pop.hidden = false;
    pop.style.top = `${r.top + scrollY - 8}px`;
    pop.style.left = `${r.left + scrollX - pop.offsetWidth - 8}px`;
    return;
  }
  const a = e.target.closest("#pop [data-act]");
  if (a) {
    const mid = popMid, on = a.textContent.includes("赞");
    closePop();
    if (a.dataset.act === "like") act("/api/like", { mid, on });
    else openInput(mid, null, "");
    return;
  }
  if (!e.target.closest("#pop")) closePop();
  const cm = e.target.closest(".cm");
  if (cm) {
    if (cm.dataset.author === "her") { if (confirm("删除这条评论？")) act("/api/delete", { cid: +cm.dataset.cid }); }
    else openInput(+cm.dataset.mid, +cm.dataset.cid, who(cm.dataset.author).name);
    return;
  }
  if (!e.target.closest("#inputbar")) $("#inputbar").hidden = true;
  const del = e.target.closest("[data-del]");
  if (del && confirm("删除这条动态？")) act("/api/delete", { mid: +del.dataset.del });
  const img = e.target.closest("img[data-full]");
  if (img) { $("#viewer img").src = img.src; $("#viewer").hidden = false; }
});
$("#viewer").addEventListener("click", () => { $("#viewer").hidden = true; });
$("#inputbar").addEventListener("submit", async (e) => {
  e.preventDefault();
  const t = $("#cinput").value.trim();
  if (!t) return;
  $("#cinput").value = "";
  $("#inputbar").hidden = true;
  await act("/api/comment", { mid: replyMid, content: t, reply_to: replyTo });
});

// ---------- 图片：读进来缩小成 data URL ----------
function shrink(file, max = 1600) {
  return new Promise((ok, bad) => {
    const img = new Image();
    img.onload = () => {
      const k = Math.min(1, max / Math.max(img.width, img.height));
      const c = document.createElement("canvas");
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
      ok(c.toDataURL("image/jpeg", 0.85));
    };
    img.onerror = bad;
    img.src = URL.createObjectURL(file);
  });
}

// ---------- 发动态 ----------
let picks = [];
function drawPicks() {
  $("#picks").innerHTML = picks.map((u) => `<img src="${u}" alt="">`).join("") +
    (picks.length < 9 ? `<label class="add">＋<input type="file" accept="image/*" multiple id="pick-file" hidden></label>` : "");
}
$("#compose-btn").addEventListener("click", () => { picks = []; drawPicks(); $("#ctext").value = ""; $("#compose").hidden = false; $("#ctext").focus(); });
$("#picks").addEventListener("change", async (e) => {
  for (const f of [...e.target.files].slice(0, 9 - picks.length)) picks.push(await shrink(f));
  drawPicks();
});
$("#publish").addEventListener("click", async () => {
  const content = $("#ctext").value.trim();
  if (!content && !picks.length) return;
  $("#compose").hidden = true;
  await act("/api/post", { content, images: picks });
  scrollTo({ top: 250, behavior: "smooth" });
});
$("#cover-file").addEventListener("change", async (e) => {
  if (e.target.files[0]) act("/api/cover", { image: await shrink(e.target.files[0]) });
});

// ---------- 新消息 ----------
$("#newbubble").addEventListener("click", async () => {
  const d = await api("/api/notices");
  S.people = d.people;
  $("#nlist").innerHTML = d.notices.map((n) => `<div class="n ${n.new ? "new" : ""}">${av(n.who, "sm")}<div class="mid">
      <div class="name">${nm(n.who)}</div><div>${n.kind === "like" ? "♡" : esc(n.content)}</div><div class="when">${ago(n.at)}</div></div>
      <div class="th">${n.thumb.img ? `<img src="${esc(n.thumb.img)}" alt="">` : esc(n.thumb.text)}</div></div>`).join("") || `<div class="empty">没有消息</div>`;
  $("#notices").hidden = false;
  act("/api/notices/seen", {});
});
document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => { b.closest(".sheet").hidden = true; }));

// ---------- 演示面板 ----------
$("#demo-btn").addEventListener("click", () => { $("#demo").hidden = !$("#demo").hidden; });
$("#demo").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-demo]");
  if (!b) return;
  b.disabled = true;
  await act(`/api/demo/${b.dataset.demo}`, {});
  b.disabled = false;
});
$("#reset").addEventListener("click", () => { if (confirm("全部清空？")) act("/api/reset", {}); });

refresh();
setInterval(refresh, 2500);
