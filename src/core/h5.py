"""
本地 H5 课表预览服务（教师 / 学生移动端查看个人课表）。

在桌面端点击"启动预览"后，通过内置 http.server 在 127.0.0.1 上提供页面，
手机与电脑在同一局域网时可直接访问（界面会给出地址），也可在桌面浏览器打开。
页面数据在启动时由当前课表生成并内嵌，无需额外接口。
"""
from __future__ import annotations

import html
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .domain import DAY_NAMES, DataSnapshot
from .grid import build_grid


def _collect(snap: DataSnapshot, entries: list[dict], week: int = 0) -> dict:
    """把课表整理为 H5 页面需要的 JSON 结构。"""
    def cells(mode: str, target: int, which: int) -> dict:
        grid = build_grid(snap, entries, mode, target, which)
        out = {}
        for (day, per), lst in grid.items():
            if not lst:
                continue
            e = lst[0]
            out[f"{day}-{per}"] = {
                "c": snap.course_name(e["course_id"]),
                "t": snap.teacher_name(e.get("teacher_id")),
                "r": snap.room_name(e.get("room_id")),
                "cls": snap.class_name(e["class_id"]),
                "color": snap.course_color(e["course_id"]),
                "lock": e.get("locked", 0),
            }
        return out

    cycle = int(snap.term.get("week_cycle") or 1)
    weeks = [0] + list(range(1, max(2, cycle) + 1))

    def item(entity: dict, mode: str) -> dict:
        return {
            "id": entity["id"],
            "name": entity["name"] if mode == "class" else
                    f"{entity['name']}（{entity.get('subject') or ''}）",
            "grid": cells(mode, entity["id"], 0),
            "grids": {str(w): cells(mode, entity["id"], w) for w in weeks},
        }

    return {
        "term": snap.term["name"],
        "cycle": cycle,
        "days": [DAY_NAMES[d - 1] for d in snap.days],
        "periods": [{"i": p, "name": snap.period_names.get(p, f"第{p}节"),
                     "time": "-".join(snap.period_times.get(p, ("", "")))}
                    for p in range(1, snap.period_count + 1)],
        "teachers": [item(t, "teacher") for t in snap.teachers.values()],
        "classes": [item(c, "class") for c in snap.classes.values()],
    }


PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1"/>
<title>智能课表 · 移动端</title>
<style>
:root{
  --primary:#5B8FF9; --primary-dark:#3A73D9; --bg:#F5F7FA; --card:#FFFFFF;
  --text:#1F2937; --muted:#6B7280; --border:#E4E8EF; --radius:14px;
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;
  background:var(--bg);color:var(--text);padding-bottom:24px}
header{background:linear-gradient(135deg,#5B8FF9,#3A73D9);color:#fff;padding:18px 16px 14px;
  border-radius:0 0 20px 20px;box-shadow:0 6px 18px rgba(74,144,217,.25)}
header h1{margin:0;font-size:19px;font-weight:600;letter-spacing:.5px}
header p{margin:6px 0 0;font-size:12px;opacity:.9}
.wrap{padding:14px 14px 0;max-width:720px;margin:0 auto}
.seg{display:flex;background:#E9EEF7;border-radius:999px;padding:4px;margin-bottom:12px}
.seg button{flex:1;border:0;background:transparent;padding:9px 0;border-radius:999px;
  font-size:14px;color:#4B5563;font-weight:500}
.seg button.on{background:#fff;color:var(--primary-dark);box-shadow:0 2px 6px rgba(31,41,55,.08)}
.row{display:flex;gap:10px;margin-bottom:14px}
select{flex:1;appearance:none;border:1px solid var(--border);background:#fff;border-radius:12px;
  padding:11px 12px;font-size:14px;color:var(--text);
  background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='%236B7280' stroke-width='2'><path d='M6 9l6 6 6-6'/></svg>");
  background-repeat:no-repeat;background-position:right 12px center}
.week{display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap}
.week span{font-size:12px;padding:6px 12px;border-radius:999px;background:#fff;
  border:1px solid var(--border);color:var(--muted)}
.week span.on{background:var(--primary);border-color:var(--primary);color:#fff}
.day{margin-bottom:16px}
.day h3{margin:0 0 8px;font-size:13px;color:var(--muted);font-weight:600;display:flex;
  align-items:center;gap:6px}
.day h3::before{content:'';width:4px;height:14px;border-radius:2px;background:var(--primary)}
.lesson{display:flex;gap:10px;background:var(--card);border-radius:var(--radius);
  padding:10px 12px;margin-bottom:8px;box-shadow:0 1px 3px rgba(31,41,55,.06);
  border-left:4px solid var(--primary);align-items:center}
.lesson .no{font-size:11px;color:var(--muted);min-width:62px;line-height:1.4}
.lesson .no b{display:block;font-size:12px;color:var(--text);font-weight:600}
.lesson .body{flex:1}
.lesson .name{font-size:15px;font-weight:600;margin-bottom:2px}
.lesson .meta{font-size:12px;color:var(--muted)}
.empty{background:#fff;border:1px dashed var(--border);border-radius:var(--radius);
  padding:26px;text-align:center;color:var(--muted);font-size:13px}
.stat{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:14px}
.stat div{background:#fff;border-radius:12px;padding:12px;text-align:center;
  box-shadow:0 1px 3px rgba(31,41,55,.06)}
.stat b{display:block;font-size:18px;color:var(--primary-dark)}
.stat span{font-size:11px;color:var(--muted)}
footer{text-align:center;font-size:11px;color:#9CA3AF;padding:16px 0 0}
</style>
</head>
<body>
<header>
  <h1>智能课表</h1>
  <p id="term"></p>
</header>
<div class="wrap">
  <div class="seg">
    <button id="btnT" class="on" onclick="switchMode('teacher')">教师课表</button>
    <button id="btnC" onclick="switchMode('class')">班级课表</button>
  </div>
  <div class="row"><select id="picker"></select></div>
  <div class="week" id="week"></div>
  <div class="stat" id="stat"></div>
  <div id="list"></div>
  <footer>SmartScheduler · 智能排课系统</footer>
</div>
<script>
const DATA = __DATA__;
let mode = 'teacher', week = 0;
const DAYS = DATA.days, PERIODS = DATA.periods;
document.getElementById('term').textContent = DATA.term + ' · 移动端查看';

function currentList(){ return mode === 'teacher' ? DATA.teachers : DATA.classes; }
function current(){ return currentList()[+document.getElementById('picker').value || 0]; }
function parity(p){ return week === 0 ? 0 : week; }

function rebuildPicker(){
  const sel = document.getElementById('picker');
  sel.innerHTML = currentList().map((x,i)=>`<option value="${i}">${x.name}</option>`).join('');
  render();
}
function switchMode(m){
  mode = m;
  document.getElementById('btnT').className = m==='teacher'?'on':'';
  document.getElementById('btnC').className = m==='class'?'on':'';
  rebuildPicker();
}
function setWeek(w){
  week = w;
  document.querySelectorAll('#week span').forEach(el=>{
    el.className = (+el.dataset.w === w) ? 'on' : '';
  });
  render();
}
function render(){
  const cur = current(); if(!cur) return;
  const grid = (cur.grids && cur.grids[String(week)]) || cur.grid || {};
  let total = 0, days = new Set();
  let html = '';
  DAYS.forEach((dn, di)=>{
    const d = di + 1;
    let rows = '';
    PERIODS.forEach(p=>{
      const cell = grid[`${d}-${p.i}`];
      if(!cell) return;
      total++; days.add(d);
      const lock = cell.lock ? ' 🔒' : '';
      rows += `<div class="lesson" style="border-left-color:${cell.color}">
        <div class="no"><b>${p.name}</b>${p.time}</div>
        <div class="body">
          <div class="name">${cell.c}${lock}</div>
          <div class="meta">${mode==='teacher' ? cell.cls : cell.t}${cell.r ? ' · ' + cell.r : ''}</div>
        </div></div>`;
    });
    if(rows) html += `<div class="day"><h3>${dn}</h3>${rows}</div>`;
  });
  document.getElementById('list').innerHTML = html ||
    '<div class="empty">本周暂无课程安排</div>';
  document.getElementById('stat').innerHTML =
    `<div><b>${total}</b><span>本周课时</span></div>
     <div><b>${days.size}</b><span>有课天数</span></div>
     <div><b>${PERIODS.length}</b><span>每日节次</span></div>`;
}
const WEEKS = [0];
for(let w=1; w<=Math.max(2, DATA.cycle || 2); w++) WEEKS.push(w);
document.getElementById('week').innerHTML = WEEKS.map(w=>`<span data-w="${w}" class="${
  w===0?'on':''}" onclick="setWeek(${w})">${
  w===0?'每周':((DATA.cycle||2)===2 ? (w===1?'单周':'双周') : `循环第${w}周`)}</span>`).join('');
document.getElementById('picker').addEventListener('change', render);
rebuildPicker();
</script>
</body>
</html>
"""


def build_html(snap: DataSnapshot, entries: list[dict], week: int = 0) -> str:
    data = _collect(snap, entries, week)
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.replace("__DATA__", payload)


class _Handler(BaseHTTPRequestHandler):
    html_text = ""

    def do_GET(self):  # noqa: N802
        body = (_Handler.html_text or "<h1>没有可显示的课表</h1>").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # 静默日志
        return


class H5Server:
    """本地 H5 预览服务器。"""

    def __init__(self):
        self.httpd: ThreadingHTTPServer | None = None
        self.port: int | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self.httpd is not None

    def start(self, html_text: str, port: int = 0) -> str:
        self.stop()
        _Handler.html_text = html_text
        # 绑定所有网卡：本机用 127.0.0.1 访问，同一 WiFi 下的手机用局域网 IP 访问。
        # 服务只提供一份只读课表 HTML，不读取本机文件、不暴露任何写接口。
        self.httpd = ThreadingHTTPServer(("0.0.0.0", port), _Handler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        return f"http://127.0.0.1:{self.port}/"

    def lan_url(self) -> str:
        """局域网地址（手机同网可访问）。"""
        if not self.port:
            return ""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
        except Exception:
            return ""
        return f"http://{ip}:{self.port}/"

    def stop(self) -> None:
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
        self.httpd = None
        self.port = None
        self._thread = None
