"""Live team dashboard: who is doing what, refreshed from origin/main in real time.

    python team/dashboard.py            # http://127.0.0.1:8090  (stdlib only, any Python 3.10+)
    python team/dashboard.py --port 8091 --every 20 --no-fetch

Every `--every` seconds it runs `git fetch origin`, reads team/tasks.json and team/status/*.md from
origin/main (what everyone has pushed, not your working copy) and pushes the new state to the
browser over Server-Sent Events. A task's state comes from its owner's status lines:
`START <id>`, `PROGRESS <id> <pct> <what>`, `NOTE <id> <technical detail>`, `DONE <id> <commit>`,
`CLAIM <id>` (backlog), `BLOCKED <id> <why>`; `SIGNAL <name>` lines feed the signal list. Click a task
to open its timeline (every line about it) and its commits (subject starting with `<id>:`).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REF = "origin/main"
TIME = re.compile(r"(\d{1,2}:\d{2})")
TOKEN = re.compile(r"^\s*(?:[-*]\s*)?(?:\d{1,2}:\d{2}\s*[—-]\s*)?(START|PROGRESS|NOTE|DONE|CLAIM|BLOCKED|SIGNAL)\s+(\S+)(.*)$")

state: dict = {"version": 0}
cond = threading.Condition()


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else ""


def read_ref(path: str) -> str:
    out = git("show", f"{REF}:{path}")
    if not out:  # not pushed yet: fall back to the working copy
        p = REPO / path
        out = p.read_text(encoding="utf-8") if p.exists() else ""
    return out


def build(fetch: bool) -> dict:
    if fetch:
        git("fetch", "-q", "origin")
    spec = json.loads(read_ref("team/tasks.json") or "{}")
    tasks = {t["id"]: {**t, "state": "done" if t.get("done") else "todo", "note": "", "by": "", "pct": 100 if t.get("done") else 0,
                       "history": [], "commits": []} for t in spec.get("tasks", [])}
    signals: list[dict] = []
    names = [ln.split()[-1] for ln in git("ls-tree", "--name-only", REF, "team/status/").splitlines()] or \
            [p.name for p in (REPO / "team/status").glob("*.md")]
    for fname in names:
        who = Path(fname).stem
        for line in read_ref(f"team/status/{Path(fname).name}").splitlines():
            m = TOKEN.match(line)
            if not m:
                continue
            kind, arg, rest = m.group(1), m.group(2), m.group(3).strip()
            if kind == "SIGNAL":
                signals.append({"name": arg, "by": who, "note": rest})
                continue
            t = tasks.get(arg)
            if not t:
                continue
            tm = TIME.search(line)
            t["history"].append({"time": tm.group(1) if tm else "", "who": who, "kind": kind, "text": rest})
            if kind == "PROGRESS":
                pm = re.match(r"(\d{1,3})%?\s*(.*)", rest)
                if pm:
                    t["pct"] = max(t["pct"], min(100, int(pm.group(1))))
                    rest = pm.group(2)
                if t["state"] in ("todo", "claimed"):
                    t.update(state="doing", by=who)
                t["note"] = rest
                continue
            if kind == "NOTE":
                continue
            if kind == "DONE":
                t["pct"] = 100
            order = {"todo": 0, "claimed": 1, "doing": 2, "blocked": 2, "done": 3}
            new = {"START": "doing", "CLAIM": "claimed", "BLOCKED": "blocked", "DONE": "done"}[kind]
            if order[new] >= order[t["state"]] or kind == "BLOCKED":
                t.update(state=new, note=rest, by=who)
    log = git("log", REF, "-15", "--pretty=format:%h\x1f%an\x1f%ar\x1f%s")
    commits = [dict(zip(("hash", "author", "when", "subject"), ln.split("\x1f"))) for ln in log.splitlines() if ln]
    for ln in git("log", REF, "-300", "--pretty=format:%h\x1f%an\x1f%ar\x1f%s").splitlines():
        parts = ln.split("\x1f")
        if len(parts) == 4:
            cm = re.match(r"\s*\[?([A-Z]+\d+[a-z]?)\]?\s*:", parts[3])
            if cm and cm.group(1) in tasks:
                tasks[cm.group(1)]["commits"].append(dict(zip(("hash", "author", "when", "subject"), parts)))
    ci = ""
    try:
        r = subprocess.run(["gh", "run", "list", "--limit", "1", "--json", "status,conclusion,displayTitle"],
                           cwd=REPO, capture_output=True, text=True, timeout=15)
        runs = json.loads(r.stdout or "[]")
        if runs:
            ci = runs[0].get("conclusion") or runs[0].get("status") or ""
    except Exception:
        pass
    return {"members": spec.get("members", {}), "tasks": list(tasks.values()), "signals": signals,
            "commits": commits, "ci": ci, "head": git("rev-parse", "--short", REF).strip(),
            "updated": time.strftime("%H:%M:%S")}


def refresher(every: int, fetch: bool) -> None:
    while True:
        try:
            new = build(fetch)
            with cond:
                if json.dumps({k: v for k, v in new.items() if k != "updated"}, sort_keys=True) != \
                        json.dumps({k: v for k, v in state.items() if k not in ("updated", "version")}, sort_keys=True):
                    state.update(new)
                    state["version"] += 1
                else:
                    state["updated"] = new["updated"]
                    state["version"] += 1  # heartbeat so the page shows the last check time
                cond.notify_all()
        except Exception as e:  # keep serving the last good state
            print("refresh failed:", e)
        time.sleep(every)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Spice Rush — team live</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#f7f7f5;--fg:#1c1c1c;--mut:#6b6b6b;--line:#dcdcd6;--card:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#141414;--fg:#ececec;--mut:#9a9a9a;--line:#2e2e2e;--card:#1d1d1d}}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,Segoe UI,sans-serif;background:var(--bg);color:var(--fg)}
header{display:flex;gap:16px;align-items:baseline;flex-wrap:wrap;padding:18px 24px 6px}
h1{font-size:20px;margin:0}.mut{color:var(--mut)}.pill{padding:2px 8px;border-radius:99px;border:1px solid var(--line);font-size:12px}
.legend{display:flex;gap:14px;flex-wrap:wrap;padding:0 24px 10px}.legend span{display:flex;gap:6px;align-items:center}
.sw{width:12px;height:12px;border-radius:3px;display:inline-block}
.lanes{padding:6px 24px 10px;display:grid;gap:10px}
.lane{display:grid;grid-template-columns:150px 1fr;gap:10px;align-items:start;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px}
.lane h2{font-size:14px;margin:4px 0}.bar{height:6px;border-radius:3px;background:var(--line);overflow:hidden;margin-top:6px}.bar i{display:block;height:100%}
.tasks{display:flex;flex-wrap:wrap;gap:8px}
.t{border:2px solid var(--c);border-radius:8px;padding:6px 8px;min-width:150px;max-width:230px;background:var(--card);position:relative}
.t .id{font-weight:600;font-size:12px;color:var(--c)}.t .tt{font-size:12.5px}.t .st{font-size:11px;color:var(--mut)}
.t.done{background:color-mix(in srgb,var(--c) 16%,var(--card))}.t.doing{box-shadow:0 0 0 3px color-mix(in srgb,var(--c) 35%,transparent);animation:p 1.6s ease-in-out infinite}
.t.claimed{border-style:dashed}.t.blocked{border-color:#dc2626}
@keyframes p{50%{box-shadow:0 0 0 6px color-mix(in srgb,var(--c) 15%,transparent)}}
@media (prefers-reduced-motion:reduce){.t.doing{animation:none}}
.ck{position:absolute;top:5px;right:7px;font-size:13px}
.row{display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:0 24px 24px}@media(max-width:900px){.row{grid-template-columns:1fr}}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}.box h3{margin:2px 0 8px;font-size:14px}
.box li{margin:3px 0;font-size:12.5px;list-style:none}.box ul{padding:0;margin:0}
code{font-size:12px}
.t{cursor:pointer}.t:hover{transform:translateY(-1px)}.t:focus-visible{outline:2px solid var(--c);outline-offset:2px}
.mini{height:4px;border-radius:2px;background:var(--line);margin-top:5px;overflow:hidden}.mini i{display:block;height:100%;background:var(--c)}
dialog{border:1px solid var(--line);border-radius:12px;background:var(--card);color:var(--fg);width:min(720px,92vw);padding:0}
dialog::backdrop{background:#0007}.dh{padding:14px 18px;border-bottom:4px solid var(--c)}.dh h3{margin:0 0 4px}
.db{padding:12px 18px 18px;max-height:65vh;overflow:auto}.db h4{margin:12px 0 6px;font-size:13px}
.ev{display:grid;grid-template-columns:52px 70px 80px 1fr;gap:6px;font-size:12.5px;padding:3px 0;border-bottom:1px dashed var(--line)}
.k{font-weight:600}.close{float:right;border:1px solid var(--line);background:none;color:var(--fg);border-radius:6px;padding:2px 10px;cursor:pointer}
</style></head><body>
<header><h1>Spice Rush — who is doing what</h1><span class="mut" id="meta"></span><span class="pill" id="ci"></span></header>
<div class="legend" id="legend"></div><div class="lanes" id="lanes"></div>
<dialog id="dlg"></dialog>
<div class="row"><div class="box"><h3>Signals (who unblocked whom)</h3><ul id="sig"></ul></div>
<div class="box"><h3>Latest commits on origin/main</h3><ul id="log"></ul></div></div>
<script>
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const ICON={done:"✅",doing:"⏳",claimed:"🔖",blocked:"⛔",todo:"☐"};
function render(s){
  const m=s.members||{};document.getElementById("meta").textContent=`origin/main ${s.head||""} · checked ${s.updated||""}`;
  document.getElementById("ci").textContent="CI: "+(s.ci||"?");
  document.getElementById("legend").innerHTML=Object.entries(m).map(([k,v])=>`<span><i class="sw" style="background:${v.color}"></i>${esc(v.label)}</span>`).join("")+
    `<span class="mut">✅ done · ⏳ in progress · 🔖 claimed · ⛔ blocked · ☐ to do</span>`;
  document.getElementById("lanes").innerHTML=Object.entries(m).map(([k,v])=>{
    const ts=(s.tasks||[]).filter(t=>t.owner===k);const d=ts.filter(t=>t.state==="done").length;const pct=ts.length?Math.round(100*d/ts.length):0;
    return `<div class="lane" style="--c:${v.color}"><div><h2 style="color:${v.color}">${esc(v.label)}</h2><div class="mut">${d}/${ts.length} done</div>
      <div class="bar"><i style="width:${pct}%;background:${v.color}"></i></div></div><div class="tasks">${ts.map(t=>
      `<div class="t ${t.state}" tabindex="0" data-id="${esc(t.id)}" title="${esc(t.note)}"><span class="ck">${ICON[t.state]}</span><div class="id">${esc(t.id)}${t.signal?` → ${esc(t.signal)}`:""}</div>
       <div class="tt">${esc(t.title)}</div><div class="st">${t.state==="todo"?"":esc(t.state)+(t.by&&t.owner==="SHARED"?" by "+esc(t.by):"")}${t.pct?" · "+t.pct+"%":""}</div>
       <div class="mini"><i style="width:${t.pct||0}%"></i></div></div>`).join("")}</div></div>`}).join("");
  document.getElementById("sig").innerHTML=(s.signals||[]).slice().reverse().map(x=>`<li><b>${esc(x.name)}</b> <span class="mut">from ${esc(x.by)}</span> ${esc(x.note)}</li>`).join("")||'<li class="mut">none yet</li>';
  document.getElementById("log").innerHTML=(s.commits||[]).map(c=>`<li><code>${esc(c.hash)}</code> <b>${esc(c.author)}</b> <span class="mut">${esc(c.when)}</span> — ${esc(c.subject)}</li>`).join("");
}
let S={},OPEN=null;
function openTask(id){const t=(S.tasks||[]).find(x=>x.id===id);if(!t)return;OPEN=id;const c=(S.members[t.owner]||{}).color||"#888";
  const d=document.getElementById("dlg");d.style.setProperty("--c",c);
  d.innerHTML=`<div class="dh"><button class="close" onclick="this.closest('dialog').close()">Close</button><h3>${ICON[t.state]} ${esc(t.id)} — ${esc(t.title)}</h3>
   <div class="mut">${esc((S.members[t.owner]||{}).label||t.owner)} · ${esc(t.state)} · ${t.pct||0}%${t.signal?" · unblocks with SIGNAL "+esc(t.signal):""}</div>
   <div class="bar"><i style="width:${t.pct||0}%;background:${c}"></i></div></div>
   <div class="db"><h4>Latest</h4><div>${esc(t.note)||'<span class="mut">no report yet</span>'}</div>
   <h4>Timeline (what was achieved)</h4>${(t.history||[]).slice().reverse().map(e=>`<div class="ev"><span class="mut">${esc(e.time)}</span><span>${esc(e.who)}</span><span class="k">${esc(e.kind)}</span><span>${esc(e.text)}</span></div>`).join("")||'<div class="mut">nothing logged yet</div>'}
   <h4>Commits</h4>${(t.commits||[]).map(c=>`<div class="ev"><code>${esc(c.hash)}</code><span>${esc(c.author)}</span><span class="mut">${esc(c.when)}</span><span>${esc(c.subject)}</span></div>`).join("")||'<div class="mut">no commits tagged '+esc(t.id)+': yet</div>'}</div>`;
  if(!d.open)d.showModal();}
document.addEventListener("click",e=>{const el=e.target.closest(".t[data-id]");if(el)openTask(el.dataset.id)});
document.addEventListener("keydown",e=>{const el=e.target.closest&&e.target.closest(".t[data-id]");if(el&&(e.key==="Enter"||e.key===" ")){e.preventDefault();openTask(el.dataset.id)}});
document.getElementById("dlg").addEventListener("close",()=>OPEN=null);
const _render=render;render=s=>{S=s;_render(s);if(OPEN&&document.getElementById("dlg").open)openTask(OPEN)};
fetch("/state").then(r=>r.json()).then(render);
const es=new EventSource("/events");es.onmessage=e=>render(JSON.parse(e.data));
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/state":
            with cond:
                body = json.dumps(state).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            seen = -1
            try:
                while True:
                    with cond:
                        cond.wait_for(lambda: state["version"] != seen, timeout=30)
                        seen, data = state["version"], json.dumps(state)
                    self.wfile.write(f"data: {data}\n\n".encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
        else:
            self.send_error(404)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--every", type=int, default=20, help="seconds between git fetches")
    ap.add_argument("--no-fetch", action="store_true")
    a = ap.parse_args()
    state.update(build(not a.no_fetch))
    threading.Thread(target=refresher, args=(a.every, not a.no_fetch), daemon=True).start()
    print(f"team dashboard on http://127.0.0.1:{a.port}  (refresh every {a.every}s from {REF})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
