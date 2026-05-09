"""
web_server.py  —  Pi Pico DAQ Web Dashboard
============================================
Runs on YOUR PC (Local Python 3).
Reads data from the Pico over USB and streams it live
to any browser on your WiFi network.

How to run:
  1. Make sure main.py is running on your Pico (LED blinking)
  2. Open this file in Thonny (Local Python 3)
  3. Click Run
  4. Open http://localhost:5000 on your PC
     OR http://<your-pc-ip>:5000 from any device on your WiFi

Find your PC's IP:
  Windows: open Command Prompt and type: ipconfig
  Look for "IPv4 Address" e.g. 192.168.1.55

Install requirements (once in Thonny Shell):
  import subprocess
  subprocess.run(["pip", "install", "flask", "pyserial"])
"""

import csv
import json
import queue
import serial
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, render_template_string, jsonify, send_file

# ── Configuration ─────────────────────────────────────────────────

PORT         = "COM6"
BAUD_RATE    = 115200
TEMP_ALERT_C = 35.0
MAX_HISTORY  = 600          # samples kept in RAM (~5 minutes at 2Hz)

# ── Shared state ──────────────────────────────────────────────────

_lock        = threading.Lock()
_history     = deque(maxlen=MAX_HISTORY)
_subscribers = []           # one queue per connected browser tab
_csv_path    = None
_csv_file    = None
_csv_writer  = None

# ── CSV setup ─────────────────────────────────────────────────────

def open_csv():
    global _csv_path, _csv_file, _csv_writer
    ts         = datetime.now().strftime("%Y%m%d_%H%M%S")
    _csv_path  = Path(f"pico_web_{ts}.csv")
    _csv_file  = open(_csv_path, "w", newline="")
    _csv_writer = csv.writer(_csv_file)
    _csv_writer.writerow(["timestamp_ms", "ch0_temp_c", "ch1_pot_pct", "ch2_vsys_v"])
    print(f"[DAQ] Logging to: {_csv_path}")

# ── Serial reader thread ───────────────────────────────────────────

def serial_reader():
    open_csv()

    try:
        ser = serial.Serial(PORT, BAUD_RATE, timeout=2)
        print(f"[DAQ] Connected to Pico on {PORT}")
    except Exception as e:
        print(f"[ERROR] Cannot open {PORT}: {e}")
        print("        Is main.py running on the Pico?")
        return

    header_seen = False

    while True:
        try:
            raw  = ser.readline()
            line = raw.decode("utf-8", errors="ignore").strip()

            if not line or line.startswith("#"):
                continue

            parts = line.split(",")

            if not header_seen:
                header_seen = True
                if not parts[0][0].isdigit():
                    continue

            if len(parts) != 4:
                continue

            ts_ms = int(parts[0])
            temp  = float(parts[1])
            pot   = float(parts[2])
            vsys  = float(parts[3])

            sample = {
                "timestamp_ms": ts_ms,
                "temp":         round(temp, 2),
                "pot":          round(pot, 2),
                "vsys":         round(vsys, 3),
                "alert":        temp >= TEMP_ALERT_C,
            }

            # Save to CSV
            _csv_writer.writerow(parts)
            _csv_file.flush()

            # Push to all subscribers
            with _lock:
                _history.append(sample)
                dead = []
                for q in _subscribers:
                    try:
                        q.put_nowait(sample)
                    except queue.Full:
                        dead.append(q)
                for q in dead:
                    _subscribers.remove(q)

        except (ValueError, UnicodeDecodeError):
            continue
        except Exception as e:
            print(f"[Serial error] {e}")
            time.sleep(1)


# ── Flask app ─────────────────────────────────────────────────────

app = Flask(__name__)

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Pi Pico DAQ</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=Syne:wght@400;700;800&display=swap" rel="stylesheet"/>
<style>
:root{
  --bg:#060a0f;--surface:#0d1520;--surface2:#131f2e;--border:#1a2840;
  --temp:#ff4d6d;--pot:#00e5c0;--volt:#9d8fff;--gold:#ffcc00;
  --text:#ccd6f6;--dim:#4a6080;--bright:#e8f0ff;
  --alert-bg:rgba(255,60,80,.1);--alert-border:#ff4d6d;
}
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:'Space Mono',monospace;
  font-size:13px;min-height:100vh;overflow-x:hidden}
body::before{content:'';position:fixed;inset:0;
  background-image:radial-gradient(ellipse 80% 50% at 50% -20%,rgba(0,229,192,.06),transparent);
  pointer-events:none;z-index:0}
.shell{position:relative;z-index:1;max-width:1200px;margin:0 auto;padding:24px 20px 60px}

/* Header */
header{display:flex;align-items:center;justify-content:space-between;
  margin-bottom:32px;flex-wrap:wrap;gap:14px;
  border-bottom:1px solid var(--border);padding-bottom:20px}
.brand{display:flex;align-items:center;gap:16px}
.brand-icon{width:46px;height:46px;background:linear-gradient(135deg,var(--pot),var(--volt));
  border-radius:12px;display:flex;align-items:center;justify-content:center;font-size:22px}
.brand-name{font-family:'Syne',sans-serif;font-size:24px;font-weight:800;
  color:var(--bright);letter-spacing:-1px}
.brand-sub{color:var(--dim);font-size:10px;letter-spacing:.12em;text-transform:uppercase;margin-top:2px}
.header-right{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.pill{display:flex;align-items:center;gap:8px;background:var(--surface);
  border:1px solid var(--border);border-radius:999px;padding:7px 16px;
  font-size:11px;color:var(--dim);letter-spacing:.06em}
.dot{width:7px;height:7px;border-radius:50%;background:#333;transition:background .4s}
.dot.live{background:var(--pot);box-shadow:0 0 8px var(--pot);animation:blink 2s infinite}
@keyframes blink{0%,100%{opacity:1}50%{opacity:.3}}
.btn{display:flex;align-items:center;gap:7px;background:var(--surface2);
  border:1px solid var(--border);color:var(--text);border-radius:10px;
  padding:8px 18px;font-family:inherit;font-size:11px;cursor:pointer;
  text-decoration:none;transition:all .2s;letter-spacing:.04em}
.btn:hover{border-color:var(--pot);color:var(--pot);background:rgba(0,229,192,.06)}

/* Alert */
#alert{display:none;align-items:center;gap:10px;
  background:var(--alert-bg);border:1px solid var(--alert-border);
  border-radius:10px;padding:12px 20px;margin-bottom:20px;
  color:#ff8099;font-size:13px;animation:fadein .3s}
#alert.on{display:flex}
@keyframes fadein{from{opacity:0;transform:translateY(-6px)}to{opacity:1;transform:translateY(0)}}

/* Stat cards */
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));
  gap:14px;margin-bottom:24px}
.card{background:var(--surface);border:1px solid var(--border);
  border-radius:12px;padding:20px 22px;position:relative;overflow:hidden;
  transition:border-color .3s}
.card::after{content:'';position:absolute;top:0;left:0;right:0;
  height:2px;background:var(--c,var(--border))}
.card.temp{--c:var(--temp)}.card.pot{--c:var(--pot)}.card.volt{--c:var(--volt)}.card.rate{--c:var(--gold)}
.card-label{font-size:10px;text-transform:uppercase;letter-spacing:.12em;color:var(--dim);margin-bottom:8px}
.card-val{font-family:'Syne',sans-serif;font-size:34px;font-weight:700;
  color:var(--bright);line-height:1;transition:color .3s}
.card-unit{font-size:14px;color:var(--dim);font-weight:400}
.card-sub{font-size:10px;color:var(--dim);margin-top:6px}
.card.temp.alert .card-val{color:var(--temp)}
.card.temp.alert{border-color:var(--temp);background:rgba(255,77,109,.05)}

/* Charts */
.charts{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:24px}
@media(max-width:800px){.charts{grid-template-columns:1fr}}
.chart-card{background:var(--surface);border:1px solid var(--border);
  border-radius:12px;padding:18px 20px}
.chart-card.wide{grid-column:1/-1}
.chart-label{font-size:10px;text-transform:uppercase;letter-spacing:.1em;
  color:var(--dim);margin-bottom:14px;display:flex;align-items:center;gap:8px}
.chart-label::before{content:'';display:block;width:6px;height:6px;
  border-radius:50%;background:var(--cc,var(--border))}
.chart-card.temp .chart-label{--cc:var(--temp)}
.chart-card.pot  .chart-label{--cc:var(--pot)}
.chart-card.volt .chart-label{--cc:var(--volt)}
canvas{width:100%!important;max-height:175px}
.chart-card.wide canvas{max-height:150px}

/* Log table */
.log{background:var(--surface);border:1px solid var(--border);
  border-radius:12px;padding:18px 20px}
.log-label{font-size:10px;text-transform:uppercase;letter-spacing:.1em;
  color:var(--dim);margin-bottom:14px}
.scroll{max-height:190px;overflow-y:auto;border:1px solid var(--border);border-radius:8px}
table{width:100%;border-collapse:collapse;font-size:11.5px}
thead th{background:var(--surface2);color:var(--dim);padding:8px 12px;
  text-align:left;position:sticky;top:0;font-size:10px;
  text-transform:uppercase;letter-spacing:.06em}
tbody tr{border-top:1px solid var(--border);transition:background .15s}
tbody tr:hover{background:var(--surface2)}
tbody td{padding:6px 12px}
tbody tr:first-child{background:rgba(0,229,192,.05)}
::-webkit-scrollbar{width:4px}
::-webkit-scrollbar-track{background:var(--surface)}
::-webkit-scrollbar-thumb{background:var(--border);border-radius:2px}
footer{text-align:center;color:var(--dim);font-size:10px;
  letter-spacing:.08em;text-transform:uppercase;margin-top:36px}
</style>
</head>
<body>
<div class="shell">

<header>
  <div class="brand">
    <div class="brand-icon">📡</div>
    <div>
      <div class="brand-name">Pi Pico DAQ</div>
      <div class="brand-sub">3-Channel Live Monitor · 2 Hz · WiFi Dashboard</div>
    </div>
  </div>
  <div class="header-right">
    <div class="pill"><div class="dot" id="dot"></div><span id="status">Connecting…</span></div>
    <a class="btn" href="/download">⬇ Download CSV</a>
  </div>
</header>

<div id="alert">🌡 Temperature alert — {{ temp_alert }}°C threshold exceeded!</div>

<div class="cards">
  <div class="card temp" id="card-temp">
    <div class="card-label">Ch 0 · CPU Temp</div>
    <div class="card-val"><span id="v-temp">—</span><span class="card-unit">°C</span></div>
    <div class="card-sub" id="s-temp">Waiting…</div>
  </div>
  <div class="card pot">
    <div class="card-label">Ch 1 · Potentiometer</div>
    <div class="card-val"><span id="v-pot">—</span><span class="card-unit">%</span></div>
    <div class="card-sub">Knob position (0–100%)</div>
  </div>
  <div class="card volt">
    <div class="card-label">Ch 2 · Supply Voltage</div>
    <div class="card-val"><span id="v-volt">—</span><span class="card-unit">V</span></div>
    <div class="card-sub">USB 3.3V rail</div>
  </div>
  <div class="card rate">
    <div class="card-label">Sample Rate</div>
    <div class="card-val">2<span class="card-unit">Hz</span></div>
    <div class="card-sub" id="s-count">0 samples received</div>
  </div>
</div>

<div class="charts">
  <div class="chart-card temp">
    <div class="chart-label">CPU Temperature (°C)</div>
    <canvas id="c-temp"></canvas>
  </div>
  <div class="chart-card pot">
    <div class="chart-label">Potentiometer (%)</div>
    <canvas id="c-pot"></canvas>
  </div>
  <div class="chart-card volt wide">
    <div class="chart-label">Supply Voltage (V) — full session</div>
    <canvas id="c-volt"></canvas>
  </div>
</div>

<div class="log">
  <div class="log-label">Live sample log</div>
  <div class="scroll">
    <table>
      <thead><tr><th>Time (s)</th><th>Temp (°C)</th><th>Pot (%)</th><th>Voltage (V)</th></tr></thead>
      <tbody id="log-body"><tr><td colspan="4" style="text-align:center;padding:20px;color:var(--dim)">Waiting for data…</td></tr></tbody>
    </table>
  </div>
</div>

<footer>Pi Pico DAQ · Running on your PC · Open source</footer>
</div>

<script>
const TEMP_ALERT = {{ temp_alert }};
const MAX_PTS    = 300;
const FONT       = "'Space Mono', monospace";
let count = 0, alertOn = false;
const rows = [];

const chartOpts = (yLabel, color) => ({
  responsive:true, maintainAspectRatio:false, animation:false,
  plugins:{legend:{display:false},tooltip:{
    backgroundColor:'#131f2e',borderColor:'#1a2840',borderWidth:1,
    titleColor:'#ccd6f6',bodyColor:'#ccd6f6',
    titleFont:{family:FONT,size:11},bodyFont:{family:FONT,size:11}}},
  scales:{
    x:{ticks:{color:'#4a6080',font:{family:FONT,size:9},maxTicksLimit:6},
       grid:{color:'#1a2840'},border:{color:'#1a2840'}},
    y:{ticks:{color:'#4a6080',font:{family:FONT,size:9}},
       grid:{color:'#1a2840'},border:{color:'#1a2840'},
       title:{display:true,text:yLabel,color:'#4a6080',font:{family:FONT,size:9}}}}
});

function makeChart(id, color, yLabel){
  const ctx = document.getElementById(id).getContext('2d');
  return new Chart(ctx,{type:'line',
    data:{labels:[],datasets:[{data:[],borderColor:color,borderWidth:1.8,
      pointRadius:0,fill:true,backgroundColor:color+'15',tension:0.3}]},
    options:chartOpts(yLabel,color)});
}

const cTemp = makeChart('c-temp','#ff4d6d','°C');
const cPot  = makeChart('c-pot', '#00e5c0','%');
const cVolt = makeChart('c-volt','#9d8fff','V');

function fmt(ts){ const d=new Date(ts); return (d/1000).toFixed(1); }

function push(chart,label,val){
  chart.data.labels.push(label);
  chart.data.datasets[0].data.push(val);
  if(chart.data.labels.length>MAX_PTS){
    chart.data.labels.shift();
    chart.data.datasets[0].data.shift();
  }
  chart.update('none');
}

function handle(s){
  const t = (s.timestamp_ms/1000).toFixed(1);
  push(cTemp, t, s.temp);
  push(cPot,  t, s.pot);
  push(cVolt, t, s.vsys);

  document.getElementById('v-temp').textContent = s.temp.toFixed(1);
  document.getElementById('v-pot').textContent  = s.pot.toFixed(1);
  document.getElementById('v-volt').textContent = s.vsys.toFixed(3);
  document.getElementById('s-temp').textContent = `Reading at ${t}s`;
  document.getElementById('s-count').textContent = `${++count} samples`;

  if(s.alert && !alertOn){
    alertOn=true;
    document.getElementById('alert').classList.add('on');
    document.getElementById('card-temp').classList.add('alert');
  } else if(!s.alert && alertOn){
    alertOn=false;
    document.getElementById('alert').classList.remove('on');
    document.getElementById('card-temp').classList.remove('alert');
  }

  rows.unshift({t,temp:s.temp.toFixed(2),pot:s.pot.toFixed(2),v:s.vsys.toFixed(3)});
  if(rows.length>20) rows.pop();
  document.getElementById('log-body').innerHTML = rows.map((r,i)=>`
    <tr${i===0?' style="background:rgba(0,229,192,.05)"':''}>
      <td>${r.t}</td><td>${r.temp}</td><td>${r.pot}</td><td>${r.v}</td>
    </tr>`).join('');
}

function connect(){
  const dot  = document.getElementById('dot');
  const stat = document.getElementById('status');
  const es   = new EventSource('/stream');
  es.onopen    = ()=>{ dot.classList.add('live'); stat.textContent='Live'; };
  es.onmessage = e => handle(JSON.parse(e.data));
  es.onerror   = ()=>{ dot.classList.remove('live'); stat.textContent='Reconnecting…'; };
}

connect();
</script>
</body>
</html>"""


@app.route("/")
def index():
    return render_template_string(DASHBOARD_HTML, temp_alert=TEMP_ALERT_C)


@app.route("/stream")
def stream():
    def gen():
        with _lock:
            snapshot = list(_history)[-60:]
        for s in snapshot:
            yield f"data: {json.dumps(s)}\n\n"

        q = queue.Queue(maxsize=20)
        with _lock:
            _subscribers.append(q)
        try:
            while True:
                try:
                    s = q.get(timeout=5)
                    yield f"data: {json.dumps(s)}\n\n"
                except queue.Empty:
                    yield ": keepalive\n\n"
        except GeneratorExit:
            with _lock:
                if q in _subscribers:
                    _subscribers.remove(q)

    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})


@app.route("/download")
def download():
    if _csv_path and _csv_path.exists():
        return send_file(str(_csv_path.resolve()), mimetype="text/csv",
                         as_attachment=True, download_name=_csv_path.name)
    return jsonify({"error": "No CSV yet"}), 404


@app.route("/status")
def status():
    with _lock:
        latest = _history[-1] if _history else {}
    return jsonify({"samples": len(_history), "latest": latest})


# ── Start ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    t = threading.Thread(target=serial_reader, daemon=True)
    t.start()

    import socket
    hostname = socket.gethostname()
    try:
        local_ip = socket.gethostbyname(hostname)
    except:
        local_ip = "your-pc-ip"

    print("=" * 55)
    print("  Pi Pico DAQ — Web Dashboard")
    print("  Open in any browser on your WiFi:")
    print(f"    http://localhost:5000          (this PC)")
    print(f"    http://{local_ip}:5000   (other devices)")
    print(f"  Temp alert threshold: {TEMP_ALERT_C}°C")
    print("  Press Ctrl+C to stop.")
    print("=" * 55)

    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)