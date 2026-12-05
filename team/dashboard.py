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
import sys
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
REF = "origin/main"
TIME = re.compile(r"(\d{1,2}:\d{2})")
TOKEN = re.compile(r"^\s*(?:[-*]\s*)?(?:\d{1,2}:\d{2}\s*[—-]\s*)?(START|PROGRESS|NOTE|FIG|DONE|CLAIM|BLOCKED|SIGNAL)\s+(\S+)(.*)$")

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


def list_ref(folder: str) -> list[str]:
    """Files directly in a repo folder: pushed (origin/main) plus not-yet-pushed working-copy files."""
    names = {ln.strip() for ln in git("ls-tree", "--name-only", f"{REF}:{folder}").splitlines() if ln.strip()}
    d = REPO / folder
    if d.is_dir():
        names |= {p.name for p in d.iterdir() if p.is_file()}
    return sorted(f"{folder}/{n}" for n in names)


def build(fetch: bool) -> dict:
    if fetch:
        git("fetch", "-q", "origin")
    spec = json.loads(read_ref("team/tasks.json") or "{}")
    tasks = {t["id"]: {**t, "state": "done" if t.get("done") else "todo", "note": "", "by": "", "pct": 100 if t.get("done") else 0,
                       "history": [], "commits": [], "figs": []} for t in spec.get("tasks", [])}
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
            if kind == "FIG":
                fp, _, cap = rest.partition(" ")
                t["figs"] = [f for f in t["figs"] if f["path"] != fp]  # newest FIG for a file wins
                t["figs"].append({"path": fp, "caption": cap.strip()})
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
    return {"members": spec.get("members", {}), "domains": spec.get("domains", {}), "milestones": spec.get("milestones", []), "final": spec.get("final", {}),
            "tasks": list(tasks.values()), "signals": signals,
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
svg{display:block;margin:0 auto 30px}
svg text{fill:var(--fg)}.n{cursor:pointer}.n:hover rect{filter:brightness(1.06)}

.t{cursor:pointer}.t:hover{transform:translateY(-1px)}.t:focus-visible{outline:2px solid var(--c);outline-offset:2px}
.mini{height:4px;border-radius:2px;background:var(--line);margin-top:5px;overflow:hidden}.mini i{display:block;height:100%;background:var(--c)}
dialog{border:1px solid var(--line);border-radius:12px;background:var(--card);color:var(--fg);width:min(720px,92vw);padding:0}
dialog::backdrop{background:#0007}.dh{padding:14px 18px;border-bottom:4px solid var(--c)}.dh h3{margin:0 0 4px}
.db{padding:12px 18px 18px;max-height:65vh;overflow:auto}.db h4{margin:12px 0 6px;font-size:13px}
.ev{display:grid;grid-template-columns:52px 70px 80px 1fr;gap:6px;font-size:12.5px;padding:3px 0;border-bottom:1px dashed var(--line)}
.anim{margin:10px 0}.anim .steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px}
.anim .step,.anim .kp,.anim .ch,.db figure{opacity:0;animation:rise .7s cubic-bezier(.2,.8,.2,1) forwards}
.anim .step{border:1px solid var(--line);border-top:3px solid var(--c);border-radius:8px;padding:8px 10px;font-size:12.5px;background:var(--bg)}
.anim .step b{display:block;margin-bottom:3px}
.anim .kps{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin:10px 0}
.anim .kp{border:1px solid var(--line);border-radius:8px;padding:8px 10px;background:var(--bg)}
.anim .kp b{display:block;font-size:22px;color:var(--c);font-variant-numeric:tabular-nums}.anim .kp span{font-size:11px;color:var(--mut)}
.anim .ch{margin:12px 0;border:1px solid var(--line);border-radius:8px;padding:10px 12px;background:var(--bg)}
.anim .ch h5{margin:0 0 8px;font-size:12.5px}.anim .cap{font-size:11px;color:var(--mut);margin-top:6px}
.anim .br{display:grid;grid-template-columns:150px 1fr 70px;gap:8px;align-items:center;font-size:11.5px;margin:3px 0}
.anim .br .tr{height:12px;background:var(--line);border-radius:6px;overflow:hidden}
.anim .br .tr i{display:block;height:100%;border-radius:6px;transform-origin:left;transform:scaleX(0);animation:growx 1s cubic-bezier(.2,.8,.2,1) forwards}
.anim .br .v{text-align:right;font-variant-numeric:tabular-nums}
.anim svg{margin:0;overflow:visible}.anim svg rect.hb{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:growy .8s cubic-bezier(.2,.8,.2,1) forwards}
.anim svg path.ref{stroke-dasharray:400;stroke-dashoffset:400;animation:draw 1.2s ease-out forwards;filter:drop-shadow(0 0 4px var(--c))}
@keyframes rise{from{opacity:0;transform:translateY(12px) scale(.98)}to{opacity:1;transform:none}}
@keyframes growx{to{transform:scaleX(1)}}@keyframes growy{to{transform:scaleY(1)}}@keyframes draw{to{stroke-dashoffset:0}}
@media (prefers-reduced-motion:reduce){.anim *,.db figure{animation:none!important;opacity:1!important;transform:none!important;stroke-dashoffset:0!important}}
.k{font-weight:600}.close{float:right;border:1px solid var(--line);background:none;color:var(--fg);border-radius:6px;padding:2px 10px;cursor:pointer}
</style></head><body>
<header><h1>Spice Rush — who is doing what</h1><a href="/map" style="font-weight:600;color:#fff;background:#d97706;padding:4px 12px;border-radius:99px;text-decoration:none;font-size:13px">Live map →</a><a href="/deck" style="font-weight:600;color:#fff;background:#2563eb;padding:4px 12px;border-radius:99px;text-decoration:none;font-size:13px;margin-left:6px">Presentation →</a><span class="mut" id="meta"></span><span class="pill" id="ci"></span></header>
<div class="legend" id="legend"></div><div id="wrap" style="overflow-x:auto;padding:0 6px"></div>
<dialog id="dlg"></dialog>
<div class="row"><div class="box"><h3>Signals (who unblocked whom)</h3><ul id="sig"></ul></div>
<div class="box"><details><summary style="cursor:pointer;font-weight:600">Latest commits on origin/main</summary><ul id="log" style="margin-top:8px"></ul></details></div></div>
<script>
const FICON={done:"✓",doing:"…",claimed:"◇",blocked:"✕",todo:""};
function wrapText(t,n){const w=String(t).split(" ");const out=[];let cur="";for(const x of w){if((cur+" "+x).trim().length>n){if(cur)out.push(cur);cur=x}else cur=(cur+" "+x).trim()}if(cur)out.push(cur);return out}
function renderFlow(S){
    const lanes=Object.keys(S.members||{}),M=S.milestones||[],LW=270,NH=50,GAP=12,PAD=18,RH=44,HD=30,AV=Math.max(1150,document.documentElement.clientWidth-30),CW=(AV-LW-20)/Math.max(1,lanes.length),NW=CW-18;
  const W=LW+lanes.length*CW+20;let y=90;const pos={},bands=[];
  const laneX=i=>LW+i*CW+(CW-NW)/2;
  for(const m of M){
    const per=lanes.map(l=>(S.tasks||[]).filter(t=>t.owner===l&&t.ms===m.id));

    const done=(S.tasks||[]).filter(t=>t.ms===m.id&&t.state==="done");
    const all=(S.tasks||[]).filter(t=>t.ms===m.id);
    const notes=done.map(t=>"✓ "+t.id+" "+t.title);
    const summary=(notes.length?notes.join(" · "):(all.some(t=>t.state==="doing")?"in progress: "+all.filter(t=>t.state==="doing").map(t=>t.id+(t.pct?" "+t.pct+"%":"")).join(", "):"not started"));
    const hmax=Math.max(0,...per.map(a=>a.length?HD+a.length*RH+8:0));const h=Math.max(150,hmax+2*PAD);
    bands.push({m,y,h,done:done.length,total:all.length,summary});
    per.forEach((arr,i)=>{if(arr.length)pos[m.id+"-"+i]={x:laneX(i),y:y+PAD,h:HD+arr.length*RH+8,ts:arr,lane:i,owner:lanes[i],ms:m.title}});
    y+=h+10;
  }
  const finalY=y+30,H=finalY+90,cx=W/2;
  let svg=`<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Project flow">
  <defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="var(--mut)"/></marker></defs>`;
  // lane headers
  lanes.forEach((l,i)=>{const c=S.members[l].color;svg+=`<rect x="${laneX(i)}" y="62" width="${NW}" height="6" rx="3" fill="${c}"/><text x="${laneX(i)+NW/2}" y="56" text-anchor="middle" font-weight="600" fill="${c}" style="fill:${c}">${esc(S.members[l].label)}</text>`});
  // start node
  svg+=`<rect x="${cx-110}" y="6" width="220" height="34" rx="17" fill="var(--card)" stroke="var(--fg)"/><text x="${cx}" y="28" text-anchor="middle" font-weight="600">Start · plan agreed</text>`;
  // bands
  for(const b of bands){
    const pct=b.total?Math.round(100*b.done/b.total):0;
    svg+=`<rect x="6" y="${b.y}" width="${W-12}" height="${b.h}" rx="10" fill="var(--band)" stroke="var(--line)"/>`;
    svg+=`<text x="20" y="${b.y+24}" font-weight="700" font-size="15">${esc(b.m.title)}</text>`;
    wrapText(b.m.goal,40).forEach((ln,i)=>svg+=`<text x="20" y="${b.y+44+i*16}" font-size="12" class="mut" style="fill:var(--mut)">${esc(ln)}</text>`);
    const gy=b.y+44+wrapText(b.m.goal,40).length*16+8;
    svg+=`<rect x="20" y="${gy}" width="200" height="6" rx="3" fill="var(--line)"/><rect x="20" y="${gy}" width="${2*pct}" height="6" rx="3" fill="#16a34a"/>`;
    svg+=`<text x="20" y="${gy+22}" font-size="12" font-weight="600">${b.done}/${b.total} done</text>`;
    wrapText("Achieved: "+b.summary,40).slice(0,4).forEach((ln,i)=>svg+=`<text x="20" y="${gy+40+i*15}" font-size="11.5">${esc(ln)}</text>`);
  }
  // edges: start -> first of each lane; within lane sequential; last -> final
  const byLane=lanes.map((l,i)=>Object.values(pos).filter(p=>p.lane===i).sort((a,b)=>a.y-b.y));
  const edge=(x1,y1,x2,y2,c,dash)=>{const my=(y1+y2)/2;svg+=`<path d="M${x1},${y1} C${x1},${my} ${x2},${my} ${x2},${y2}" fill="none" stroke="${c}" stroke-width="2" ${dash?'stroke-dasharray="5 5"':''} marker-end="url(#ar)" opacity=".8"/>`};
  byLane.forEach((arr,i)=>{if(!arr.length)return;const c=S.members[lanes[i]].color;
    const lx=arr[0].x+NW/2;edge(cx,40,lx,62,c,lanes[i]==="SHARED");if(arr[0].y>90)svg+=`<path d="M${lx},70 L${lx},${arr[0].y}" stroke="${c}" stroke-width="2" stroke-dasharray="${lanes[i]==="SHARED"?"5 5":"2 6"}" opacity=".55" marker-end="url(#ar)"/>`;
    for(let k=1;k<arr.length;k++)edge(arr[k-1].x+NW/2,arr[k-1].y+arr[k-1].h,arr[k].x+NW/2,arr[k].y,c,lanes[i]==="SHARED");
    const last=arr[arr.length-1];svg+=`<path d="M${lx},${last.y+last.h} L${lx},${finalY-26} Q${lx},${finalY-6} ${lx+(cx-lx)*0.15},${finalY-6} L${cx+(lx-cx)*0.5},${finalY-6} Q${cx+(lx-cx)*0.2},${finalY-6} ${cx+(lx-cx)*0.3},${finalY}" fill="none" stroke="${c}" stroke-width="2" ${lanes[i]==="SHARED"?'stroke-dasharray="5 5"':''} opacity=".8"/>`});
  // nodes
  for(const p of Object.values(pos)){const c=S.members[p.owner].color,ts=p.ts,n=ts.length;
    const d=ts.filter(t=>t.state==="done").length,pct=Math.round(ts.reduce((a,t)=>a+(t.pct||0),0)/n);
    const doing=ts.some(t=>t.state==="doing"),blocked=ts.some(t=>t.state==="blocked"),all=d===n;
    const H=p.h,cut=(x,n)=>x.length>n?x.slice(0,n-1)+"…":x;
    svg+=`<g><rect x="${p.x}" y="${p.y}" width="${NW}" height="${H}" rx="10" fill="${all?c:"var(--card)"}" fill-opacity="${all?0.14:1}" stroke="${blocked?"#dc2626":c}" stroke-width="${doing?2.6:1.5}" ${p.owner==="SHARED"?'stroke-dasharray="4 3"':''}/>
    <rect x="${p.x}" y="${p.y+H-4}" width="${NW*pct/100}" height="4" rx="2" fill="${c}"/>
    <text x="${p.x+10}" y="${p.y+18}" font-size="11.5" font-weight="700" style="fill:${c}">${esc(S.members[p.owner].label)} · ${d}/${n} done${doing?" · working":""}${all?" ✓":""}</text>`;
    ts.forEach((t,k)=>{const ry=p.y+HD+k*RH;
      const dm=(S.domains||{})[t.domain]||{color:"#888",label:""};
      svg+=`<g class="n" data-ids="${esc(t.id)}" opacity="${window.DF&&window.DF!==t.domain?0.22:1}"><title>${esc(t.id+" — "+t.title+" · "+(t.desc||"")+(t.note?" · latest: "+t.note:""))}</title>
      <rect x="${p.x+4}" y="${ry-2}" width="${NW-8}" height="${RH-4}" rx="6" fill="${t.state==="done"?c:"transparent"}" fill-opacity=".12"/>
      <circle cx="${p.x+NW-34}" cy="${ry+15}" r="5" fill="${dm.color}"><title>${esc(dm.label)}</title></circle>
      <text x="${p.x+10}" y="${ry+13}" font-size="12" font-weight="600"><tspan style="fill:${c}">${esc(t.id)}${FICON[t.state]?" "+FICON[t.state]:""}</tspan> ${esc(cut(t.title,Math.floor((NW-40)/6.6)))}</text>
      <text x="${p.x+10}" y="${ry+29}" font-size="11" style="fill:var(--mut)">${esc(cut(t.desc||"",Math.floor((NW-40)/5.6)))}${t.pct&&t.state!=="done"?" · "+t.pct+"%":""}</text>
      <circle cx="${p.x+NW-16}" cy="${ry+15}" r="8" fill="none" stroke="${c}"/><text x="${p.x+NW-16}" y="${ry+19}" text-anchor="middle" font-size="11" font-weight="700" style="fill:${c}">i</text></g>`});
    svg+=`</g>`}
  // final merge node
  const F=S.final||{};svg+=`<rect x="${cx-170}" y="${finalY}" width="340" height="58" rx="14" fill="#16a34a" fill-opacity=".15" stroke="#16a34a" stroke-width="2"/>
  <text x="${cx}" y="${finalY+24}" text-anchor="middle" font-weight="700">${esc(F.title||"Done")}</text><text x="${cx}" y="${finalY+44}" text-anchor="middle" font-size="11.5">${esc(F.goal||"")}</text></svg>`;
  document.getElementById("wrap").innerHTML=svg;
}

const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const ICON={done:"✅",doing:"⏳",claimed:"🔖",blocked:"⛔",todo:"☐"};
function render(s){
  const m=s.members||{};document.getElementById("meta").textContent=`origin/main ${s.head||""} · checked ${s.updated||""}`;
  document.getElementById("ci").textContent="CI: "+(s.ci||"?");
  document.getElementById("legend").innerHTML=`<span class="mut">Domains (click to highlight):</span>`+Object.entries(s.domains||{}).map(([k,v])=>`<span data-dom="${k}" style="cursor:pointer;${window.DF===k?"text-decoration:underline;font-weight:600":""}"><i class="sw" style="background:${v.color};border-radius:50%"></i>${esc(v.label)}</span>`).join("")+`<br style="flex-basis:100%">`+Object.entries(m).map(([k,v])=>`<span><i class="sw" style="background:${v.color}"></i>${esc(v.label)}</span>`).join("")+
    `<span class="mut">✅ done · ⏳ in progress · 🔖 claimed · ⛔ blocked · ☐ to do</span>`;
  renderFlow(s);
  document.getElementById("sig").innerHTML=(s.signals||[]).slice().reverse().map(x=>`<li><b>${esc(x.name)}</b> <span class="mut">from ${esc(x.by)}</span> ${esc(x.note)}</li>`).join("")||'<li class="mut">none yet</li>';
  document.getElementById("log").innerHTML=(s.commits||[]).map(c=>`<li><code>${esc(c.hash)}</code> <b>${esc(c.author)}</b> <span class="mut">${esc(c.when)}</span> — ${esc(c.subject)}</li>`).join("");
}
let S={},OPEN=null;
function openTask(ids){ids=String(ids).split(",");const tt=(S.tasks||[]).filter(x=>ids.includes(x.id));if(!tt.length)return;OPEN=ids.join(",");const t=tt[0];const c=(S.members[t.owner]||{}).color||"#888";
  const d=document.getElementById("dlg");d.style.setProperty("--c",c);
  const lab=(S.members[t.owner]||{}).label||t.owner,dn=tt.filter(x=>x.state==="done").length;
  d.innerHTML=`<div class="dh"><button class="close" onclick="this.closest('dialog').close()">Close</button><h3>${esc(lab)} · ${esc((S.milestones||[]).find(m=>m.id===t.ms)?.title||"")} <span style="font-size:12px;padding:2px 8px;border-radius:99px;color:#fff;background:${((S.domains||{})[t.domain]||{}).color||"#888"}">${esc(((S.domains||{})[t.domain]||{}).label||"")}</span></h3>
   <div class="mut">${dn}/${tt.length} done</div></div><div class="db">${tt.map(t=>`
   <h4>${ICON[t.state]} ${esc(t.id)} — ${esc(t.title)} <span class="mut">· ${esc(t.state)} · ${t.pct||0}%${t.signal?" · SIGNAL "+esc(t.signal):""}</span></h4>
   <div class="bar"><i style="width:${t.pct||0}%;background:${c}"></i></div>
   <div style="margin:6px 0"><b>What:</b> ${esc(t.desc||"")}</div>
   <div style="margin:6px 0;padding:8px 10px;border-left:3px solid ${c};background:var(--bg)"><b>Technical overview:</b> ${esc(t.tech||"")}</div>
   <div style="margin:6px 0"><b>Latest:</b> ${esc(t.note)||'<span class="mut">no report yet</span>'}</div>
   <div class="anim" data-tid="${esc(t.id)}"></div>
   ${(t.figs||[]).length?`<div style="display:flex;flex-wrap:wrap;gap:8px;margin:8px 0">${t.figs.map(f=>/[.](png|svg|jpg|gif)$/i.test(f.path)?`<figure style="margin:0;max-width:100%"><a href="/files/${esc(f.path)}" target="_blank"><img src="/files/${esc(f.path)}" style="max-width:100%;max-height:320px;border:1px solid var(--line);border-radius:6px"></a><figcaption class="mut" style="font-size:11.5px">${esc(f.caption)}</figcaption></figure>`:`<a href="/files/${esc(f.path)}" target="_blank">📄 ${esc(f.caption||f.path)}</a>`).join("")}</div>`:""}
   ${(t.history||[]).filter(e=>e.kind==="NOTE").length?`<div style="margin:8px 0"><b>Findings</b><ul style="margin:4px 0 0 18px;padding:0">${t.history.filter(e=>e.kind==="NOTE").slice().reverse().map(e=>`<li style="list-style:disc;margin:3px 0">${esc(e.text)} <span class="mut">(${esc(e.who)} ${esc(e.time)})</span></li>`).join("")}</ul></div>`:""}
   <details style="margin-top:8px"><summary class="mut" style="cursor:pointer">Log (${(t.history||[]).filter(e=>e.kind!=="NOTE").length} events, ${(t.commits||[]).length} commits)</summary>
   ${(t.history||[]).filter(e=>e.kind!=="NOTE").slice().reverse().map(e=>`<div class="ev"><span class="mut">${esc(e.time)}</span><span>${esc(e.who)}</span><span class="k">${esc(e.kind)}</span><span>${esc(e.text)}</span></div>`).join("")}
   ${(t.commits||[]).map(c=>`<div class="ev"><code>${esc(c.hash)}</code><span>${esc(c.author)}</span><span class="mut">${esc(c.when)}</span><span>${esc(c.subject)}</span></div>`).join("")}</details>`).join("")}</div>`;
  if(!d.open)d.showModal();
  d.querySelectorAll("figure").forEach((f,i)=>f.style.animationDelay=(0.9+i*0.15)+"s");
  d.querySelectorAll(".anim[data-tid]").forEach(el=>fetch("/files/docs/results/"+el.dataset.tid+"/charts.json").then(r=>r.ok?r.json():null).then(j=>j&&animCharts(el,j)).catch(()=>{}));}
const nf=n=>Number(n).toLocaleString("en",{maximumFractionDigits:2});
function countUp(el,to,unit){const t0=performance.now(),D=1100;const f=now=>{const k=Math.min(1,(now-t0)/D),e=1-Math.pow(1-k,3);el.textContent=nf(Number.isInteger(to)?Math.round(to*e):(to*e).toFixed(2))+(unit||"");if(k<1)requestAnimationFrame(f)};requestAnimationFrame(f)}
function animCharts(el,j){let d=0;const nx=()=>(d+=0.12).toFixed(2)+"s";
  let h="";
  if(j.explain)h+=`<div class="steps">${j.explain.map(x=>`<div class="step" style="animation-delay:${nx()}"><b>${esc(x.t)}</b>${esc(x.d)}</div>`).join("")}</div>`;
  if(j.kpis)h+=`<div class="kps">${j.kpis.map((x,i)=>`<div class="kp" style="animation-delay:${nx()}"><b data-to="${x.value}" data-u="${esc(x.unit||"")}">0</b><span>${esc(x.label)}</span></div>`).join("")}</div>`;
  for(const c of j.charts||[]){const cd=nx();h+=`<div class="ch" style="animation-delay:${cd}"><h5>${esc(c.title)}</h5>`;
    if(c.type==="bars"){const f=c.log?(v=>Math.log10(1+v)):(v=>v),mx=Math.max(...c.values.map(f))||1;
      h+=c.values.map((v,i)=>{const hi=c.highlight&&String(c.labels[i]).includes(c.highlight);return `<div class="br"><span>${esc(c.labels[i])}</span><span class="tr"><i style="width:${Math.max(1.5,100*f(v)/mx)}%;background:${hi?"var(--c)":"var(--mut)"};animation-delay:${(parseFloat(cd)+0.2+i*0.07).toFixed(2)}s"></i></span><span class="v">${nf(v)}${esc(c.unit||"")}</span></div>`}).join("")+(c.log?'<div class="cap">log scale</div>':"");}
    if(c.type==="hist"){const W=640,H=130,n=c.values.length,bw=W/n,mx=Math.max(...c.values)||1;
      let s=`<svg viewBox="0 0 ${W} ${H+30}" width="100%">`;
      c.values.forEach((v,i)=>{const bh=H*v/mx;s+=`<rect class="hb" x="${i*bw+1}" y="${H-bh}" width="${bw-2}" height="${bh}" rx="2" fill="var(--c)" fill-opacity=".75" style="animation-delay:${(parseFloat(cd)+0.15+i*0.03).toFixed(2)}s"><title>${esc(c.labels[i])}: ${v}</title></rect>`;
        if(n<=24||i%Math.ceil(n/12)===0)s+=`<text x="${i*bw+bw/2}" y="${H+14}" text-anchor="middle" font-size="10" style="fill:var(--mut)">${esc(c.labels[i])}</text>`});
      if(c.ref){const k=c.labels.indexOf(String(c.ref.at));if(k>=0){const x=k*bw+bw/2;s+=`<path class="ref" d="M${x},${H} L${x},0" stroke="var(--fg)" stroke-width="2" style="animation-delay:${(parseFloat(cd)+0.8).toFixed(2)}s"/><text x="${x+5}" y="11" font-size="10.5" font-weight="600">${esc(c.ref.label)}</text>`}}
      h+=s+"</svg>";}
    if(c.caption)h+=`<div class="cap">${esc(c.caption)}</div>`;h+="</div>";}
  el.innerHTML=h;
  el.querySelectorAll("b[data-to]").forEach((b,i)=>setTimeout(()=>countUp(b,+b.dataset.to,b.dataset.u),300+i*120));}
document.addEventListener("click",e=>{const el=e.target.closest(".n[data-ids]");if(el)openTask(el.dataset.ids)});
document.getElementById("dlg").addEventListener("close",()=>OPEN=null);
document.addEventListener("click",e=>{const el=e.target.closest("[data-dom]");if(!el)return;window.DF=window.DF===el.dataset.dom?null:el.dataset.dom;render(S)});
document.getElementById("dlg").addEventListener("click",e=>{if(e.target.id==="dlg")e.target.close()});
const _render=render;render=s=>{S=s;_render(s)};
let RT;addEventListener("resize",()=>{clearTimeout(RT);RT=setTimeout(()=>S.tasks&&renderFlow(S),150)});
fetch("/state").then(r=>r.json()).then(s=>{render(s);if(location.hash)openTask(location.hash.slice(1))});
const es=new EventSource("/events");es.onmessage=e=>render(JSON.parse(e.data));
</script></body></html>"""





class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/flow"):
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
        elif self.path == "/map":
            self._send(200, "text/html; charset=utf-8", (REPO / "team" / "map.html").read_bytes())
        elif self.path.split("?")[0] in ("/deck", "/deck/"):
            self._send(200, "text/html; charset=utf-8", (REPO / "team" / "deck.html").read_bytes())
        elif self.path.startswith("/deck/"):  # the built deck: slides.json, preview/SlideN.PNG, SpiceRush.pptx
            rel = self.path[len("/deck/"):].split("?")[0]
            f = REPO / "deck" / rel
            if ".." in rel or not (rel in ("slides.json", "SpiceRush.pptx") or rel.startswith("preview/")) or not f.is_file():
                return self.send_error(404)
            ext = rel.rsplit(".", 1)[-1].lower()
            self._send(200, {"json": "application/json", "png": "image/png",
                             "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
                       .get(ext, "application/octet-stream"), f.read_bytes())
        elif self.path.startswith("/api/journey"):
            try:
                import journey
                out = journey.journey(read_ref, list_ref)
            except Exception as e:  # a missing / malformed result file
                out = {"error": f"journey failed: {e}"}
            self._send(200, "application/json", json.dumps(out).encode())
        elif self.path.startswith("/api/compare"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            try:
                import journey
                seed, ticks = int(q.get("seed", ["1"])[0]), max(20, min(600, int(q.get("ticks", ["500"])[0])))
                step, n = q.get("step", ["Adisc"])[0], int(q.get("games", ["1"])[0])
                out = (journey.compare_many(seed, max(2, min(40, n)), ticks, step, read_ref, list_ref) if n > 1
                       else journey.compare(seed, ticks, step, read_ref, list_ref))
            except Exception as e:  # engine not built, unknown step, ...
                out = {"error": f"compare failed: {e}"}
            self._send(200, "application/json", json.dumps(out).encode())
        elif self.path.startswith("/api/replay"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            try:
                import replay
                pol = [p for p in q.get("policies", [""])[0].split(",") if p]
                out = replay.replay(int(q.get("seed", ["1"])[0]), max(10, min(200, int(q.get("ticks", ["50"])[0]))), pol or None)
            except Exception as e:  # engine not built, bad policy name, ...
                out = {"error": f"replay failed: {e}"}
            self._send(200, "application/json", json.dumps(out).encode())
        elif self.path.startswith("/static/"):
            rel = self.path[len("/static/"):].split("?")[0]
            ok = rel.startswith(("map-renderer/", "player-console/assets/")) and ".." not in rel
            f = REPO / rel
            if not ok or not f.is_file():
                return self.send_error(404)
            ext = rel.rsplit(".", 1)[-1].lower()
            self._send(200, {"mjs": "text/javascript", "js": "text/javascript", "css": "text/css",
                             "json": "application/json"}.get(ext, "application/octet-stream"), f.read_bytes())
        elif self.path.startswith("/files/"):
            rel = self.path[len("/files/"):].split("?")[0]
            if not rel.startswith("docs/results/") or ".." in rel:
                return self.send_error(403)
            r = subprocess.run(["git", "show", f"{REF}:{rel}"], cwd=REPO, capture_output=True)
            data = r.stdout if r.returncode == 0 else ((REPO / rel).read_bytes() if (REPO / rel).is_file() else None)
            if data is None:
                return self.send_error(404)
            ext = rel.rsplit(".", 1)[-1].lower()
            ctype = {"png": "image/png", "svg": "image/svg+xml", "jpg": "image/jpeg", "gif": "image/gif",
                     "html": "text/html; charset=utf-8", "csv": "text/plain; charset=utf-8",
                     "json": "application/json"}.get(ext, "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(data)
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
