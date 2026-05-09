# live_graph.py  —  Live Graph on your PC
# =========================================
# What this does:
#   • Connects to your Pico on COM6
#   • Shows a live updating graph of all 3 channels
#   • Saves data to a CSV at the same time
#   • Press Ctrl+C or close the graph window to stop
#
# Run this in Thonny (Local Python 3):
#   Just click the Run button!
#
# Requirements (install once in Thonny Shell):
#   import subprocess; subprocess.run(["pip", "install", "pyserial matplotlib"])

import serial
import csv
import threading
from datetime import datetime
from pathlib import Path
from collections import deque

import matplotlib.pyplot as plt
import matplotlib.animation as animation

# ── Settings ──────────────────────────────────────────────────────

PORT          = "COM6"       # your Pico's port
BAUD_RATE     = 115200
MAX_POINTS    = 100          # how many points visible on graph at once
TEMP_ALERT_C  = 35.0         # red line on temp chart

# ── Data buffers (deque auto-drops old data) ──────────────────────

times     = deque(maxlen=MAX_POINTS)
temps     = deque(maxlen=MAX_POINTS)
pots      = deque(maxlen=MAX_POINTS)
voltages  = deque(maxlen=MAX_POINTS)
lock      = threading.Lock()

# ── CSV setup ─────────────────────────────────────────────────────

ts_str   = datetime.now().strftime("%Y%m%d_%H%M%S")
csv_path = Path(f"pico_live_{ts_str}.csv")
csv_file = open(csv_path, "w", newline="")
writer   = csv.writer(csv_file)
writer.writerow(["timestamp_ms", "ch0_temp_c", "ch1_pot_pct", "ch2_vsys_v"])
print(f"[DAQ] Saving to: {csv_path}")

# ── Serial reader thread ───────────────────────────────────────────
# Runs in the background, reads from Pico and fills the buffers

def serial_reader():
    try:
        ser = serial.Serial(PORT, BAUD_RATE, timeout=2)
        print(f"[DAQ] Connected to Pico on {PORT}")
    except Exception as e:
        print(f"[ERROR] Could not open {PORT}: {e}")
        return

    header_seen = False

    while True:
        try:
            raw  = ser.readline()
            line = raw.decode("utf-8", errors="ignore").strip()

            if not line or line.startswith("#"):
                continue

            parts = line.split(",")

            # Skip header row
            if not header_seen:
                header_seen = True
                if not parts[0][0].isdigit():
                    continue

            if len(parts) != 4:
                continue

            # Parse values
            ts_ms = int(parts[0])
            temp  = float(parts[1])
            pot   = float(parts[2])
            vsys  = float(parts[3])

            # Add to buffers (thread-safe)
            with lock:
                times.append(ts_ms / 1000.0)   # convert ms → seconds
                temps.append(temp)
                pots.append(pot)
                voltages.append(vsys)

            # Save to CSV
            writer.writerow(parts)
            csv_file.flush()

        except (ValueError, UnicodeDecodeError):
            continue
        except Exception:
            break


# Start serial reader in background thread
t = threading.Thread(target=serial_reader, daemon=True)
t.start()

# ── Graph setup ───────────────────────────────────────────────────

BG       = "#0d1117"
PANEL_BG = "#161b22"
C_TEMP   = "#ff5f5f"
C_POT    = "#00d4aa"
C_VOLT   = "#a29bfe"
C_GRID   = "#21262d"
C_AXIS   = "#8b949e"
C_WHITE  = "#e8f0f8"

fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(11, 8))
fig.patch.set_facecolor(BG)
fig.suptitle("Pi Pico DAQ — Live Monitor", color=C_WHITE,
             fontsize=14, fontweight="bold", y=0.98)

def style_ax(ax, title, ylabel, color):
    ax.set_facecolor(PANEL_BG)
    ax.set_title(title, color=C_WHITE, fontsize=10, pad=6)
    ax.set_ylabel(ylabel, color=color, fontsize=9)
    ax.tick_params(colors=C_AXIS, labelsize=8)
    ax.grid(True, color=C_GRID, linewidth=0.5)
    for spine in ax.spines.values():
        spine.set_color(C_GRID)
    ax.set_xlabel("Time (s)", color=C_AXIS, fontsize=8)

style_ax(ax1, "Ch 0 — CPU Temperature", "°C",  C_TEMP)
style_ax(ax2, "Ch 1 — Potentiometer",   "%",   C_POT)
style_ax(ax3, "Ch 2 — Supply Voltage",  "V",   C_VOLT)

# Alert line on temp chart
ax1.axhline(TEMP_ALERT_C, color=C_TEMP, linewidth=0.8,
            linestyle="--", alpha=0.5, label=f"Alert: {TEMP_ALERT_C}°C")
ax1.legend(facecolor="#21262d", edgecolor=C_GRID,
           labelcolor=C_WHITE, fontsize=8, loc="upper right")

line1, = ax1.plot([], [], color=C_TEMP, lw=1.5)
line2, = ax2.plot([], [], color=C_POT,  lw=1.5)
line3, = ax3.plot([], [], color=C_VOLT, lw=1.5)

# Value labels in top-right of each panel
label1 = ax1.text(0.98, 0.85, "", transform=ax1.transAxes,
                  color=C_TEMP, fontsize=11, fontweight="bold", ha="right")
label2 = ax2.text(0.98, 0.85, "", transform=ax2.transAxes,
                  color=C_POT,  fontsize=11, fontweight="bold", ha="right")
label3 = ax3.text(0.98, 0.85, "", transform=ax3.transAxes,
                  color=C_VOLT, fontsize=11, fontweight="bold", ha="right")

plt.tight_layout(rect=[0, 0, 1, 0.96])

# ── Animation function — called every 300ms ───────────────────────

def update(frame):
    with lock:
        if len(times) < 2:
            return line1, line2, line3

        t_data = list(times)
        t_vals = list(temps)
        p_vals = list(pots)
        v_vals = list(voltages)

    # Update lines
    line1.set_data(t_data, t_vals)
    line2.set_data(t_data, p_vals)
    line3.set_data(t_data, v_vals)

    # Auto-scale axes
    for ax, vals in [(ax1, t_vals), (ax2, p_vals), (ax3, v_vals)]:
        ax.set_xlim(t_data[0], max(t_data[-1], t_data[0] + 1))
        margin = max((max(vals) - min(vals)) * 0.2, 0.5)
        ax.set_ylim(min(vals) - margin, max(vals) + margin)

    # Update live value labels
    label1.set_text(f"{t_vals[-1]:.2f}°C")
    label2.set_text(f"{p_vals[-1]:.1f}%")
    label3.set_text(f"{v_vals[-1]:.3f}V")

    return line1, line2, line3, label1, label2, label3


# ── Run ───────────────────────────────────────────────────────────

print("[DAQ] Graph starting — close the window or press Ctrl+C to stop.")

ani = animation.FuncAnimation(fig, update, interval=300, blit=False, cache_frame_data=False)

try:
    plt.show()
finally:
    csv_file.close()
    print(f"\n[DAQ] Done. Data saved to: {csv_path.resolve()}")