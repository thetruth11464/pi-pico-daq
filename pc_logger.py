# pc_logger.py  —  Runs on YOUR PC (Local Python 3)
# ==================================================
# Connects to Pico on COM6, saves data to CSV file

import serial
import csv
from datetime import datetime
from pathlib import Path

# ── Settings ──────────────────────────────────────────────────────

PORT         = "COM6"       # your Pico's port
BAUD_RATE    = 115200
TEMP_ALERT_C = 35.0

# ── Create CSV file ───────────────────────────────────────────────

ts_str   = datetime.now().strftime("%Y%m%d_%H%M%S")
csv_path = Path(f"pico_daq_{ts_str}.csv")

print(f"[DAQ] Connecting to Pico on {PORT}...")

try:
    ser = serial.Serial(PORT, BAUD_RATE, timeout=2)
    print(f"[DAQ] Connected!")
except Exception as e:
    print(f"[ERROR] Could not open {PORT}: {e}")
    raise SystemExit(1)

print(f"[DAQ] Saving to: {csv_path}")
print(f"[DAQ] Press Stop button to finish.\n")
print(f"  {'Time(ms)':<12} {'Temp(°C)':<12} {'Pot(%)':<12} {'Voltage(V)':<12}")
print("  " + "─" * 50)

sample_count  = 0
header_written = False

with open(csv_path, "w", newline="") as f:
    writer = csv.writer(f)

    while True:
        try:
            raw  = ser.readline()
            line = raw.decode("utf-8", errors="ignore").strip()

            # Skip empty or comment lines
            if not line or line.startswith("#"):
                continue

            parts = line.split(",")

            # First line is the header
            if not header_written:
                writer.writerow(parts)
                f.flush()
                header_written = True
                continue

            # Data lines must have 4 values
            if len(parts) != 4:
                continue

            writer.writerow(parts)
            f.flush()
            sample_count += 1

            # Display in shell
            try:
                ts_ms = parts[0]
                temp  = float(parts[1])
                pot   = float(parts[2])
                vsys  = float(parts[3])
                alert = "  ⚠ TEMP ALERT!" if temp >= TEMP_ALERT_C else ""
                print(f"  {ts_ms:<12} {temp:<12.2f} {pot:<12.2f} {vsys:<12.3f}{alert}")
            except ValueError:
                pass

        except KeyboardInterrupt:
            print(f"\n[DAQ] Stopped. {sample_count} samples saved to:")
            print(f"      {csv_path.resolve()}")
            ser.close()
            break