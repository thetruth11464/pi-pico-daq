"""
analyze.py  —  Pi Pico DAQ Cross-Correlation Analysis
======================================================
How to run:
  python analyze.py pico_daq_20260506_003844.csv
  python analyze.py pico_daq_20260506_003844.csv --plot
"""

import csv
import argparse
import numpy as np
from pathlib import Path


# ── CSV loading ───────────────────────────────────────────────────

def load_csv(filepath: str) -> dict:
    """
    Read the CSV — works whether or not a header line is present.
    Columns are always: timestamp_ms, temp_c, pot_pct, vsys_v
    """
    timestamps, temp, pot, vsys = [], [], [], []

    with open(filepath, newline="") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue

            parts = line.split(",")
            if len(parts) != 4:
                continue

            # Skip the header row if present
            if parts[0].lower().startswith("timestamp") or not parts[0][0].isdigit():
                continue

            try:
                timestamps.append(float(parts[0]) / 1000.0)   # ms → seconds
                temp.append(float(parts[1]))
                pot.append(float(parts[2]))
                vsys.append(float(parts[3]))
            except ValueError:
                continue

    return {
        "timestamps": np.array(timestamps),
        "temp":       np.array(temp),
        "pot":        np.array(pot),
        "vsys":       np.array(vsys),
    }


# ── Signal processing ─────────────────────────────────────────────

def normalise(signal: np.ndarray) -> np.ndarray:
    mu  = signal.mean()
    std = signal.std()
    if std < 1e-9:
        return signal - mu
    return (signal - mu) / std


def cross_correlate(x, y):
    n    = len(x)
    corr = np.correlate(x, y, mode="full")
    corr = corr / n
    lags = np.arange(-(n - 1), n)
    return lags, corr


def find_peak_lag(lags, corr):
    peak_idx = np.argmax(np.abs(corr))
    return lags[peak_idx], corr[peak_idx]


# ── Analysis ──────────────────────────────────────────────────────

def analyse(data: dict) -> dict:
    timestamps = data["timestamps"]
    n          = len(timestamps)

    if n < 10:
        raise ValueError("Not enough samples.")

    duration    = timestamps[-1] - timestamps[0]
    sample_rate = (n - 1) / duration if duration > 0 else 2.0

    temp_z = normalise(data["temp"])
    pot_z  = normalise(data["pot"])

    lags, corr          = cross_correlate(pot_z, temp_z)
    peak_lag, peak_corr = find_peak_lag(lags, corr)
    latency_s           = peak_lag / sample_rate

    return {
        "n":              n,
        "duration_s":     duration,
        "sample_rate_hz": sample_rate,
        "temp_mean":      data["temp"].mean(),
        "temp_max":       data["temp"].max(),
        "pot_mean":       data["pot"].mean(),
        "pot_max":        data["pot"].max(),
        "vsys_mean":      data["vsys"].mean(),
        "lags":           lags,
        "corr":           corr,
        "peak_lag":       peak_lag,
        "peak_corr":      peak_corr,
        "latency_s":      latency_s,
        "timestamps_rel": timestamps - timestamps[0],
        "temp":           data["temp"],
        "pot":            data["pot"],
        "vsys":           data["vsys"],
        "temp_z":         temp_z,
        "pot_z":          pot_z,
    }


def print_results(results, filepath):
    print()
    print(f"  File        : {filepath}")
    print(f"  Samples     : {results['n']}")
    print(f"  Duration    : {results['duration_s']:.1f} s  ({results['duration_s']/60:.1f} min)")
    print(f"  Sample rate : {results['sample_rate_hz']:.2f} Hz")
    print()
    print("  ── Signal Statistics ───────────────────────────────")
    print(f"  CPU Temp    : mean={results['temp_mean']:.2f}°C   max={results['temp_max']:.2f}°C")
    print(f"  Pot Position: mean={results['pot_mean']:.1f}%    max={results['pot_max']:.1f}%")
    print(f"  Voltage     : mean={results['vsys_mean']:.3f}V")
    print()
    print("  ── Cross-Correlation: Pot → Temp ───────────────────")
    print(f"  Peak correlation : {results['peak_corr']:+.3f}  at lag {results['latency_s']:+.1f} s")
    print()

    if abs(results["peak_corr"]) < 0.3:
        print("  ⚠  Weak correlation — try twisting the knob more")
        print("     during recording for stronger results.")
    elif results["latency_s"] > 0:
        print(f"  ✔  Temp responds ~{results['latency_s']:.1f}s AFTER pot changes.")
    else:
        print(f"  ✔  Signals are closely synchronised.")
    print()


# ── Plotting ──────────────────────────────────────────────────────

def plot_results(results, csv_path):
    try:
        import matplotlib.pyplot as plt
        import matplotlib.gridspec as gridspec
    except ImportError:
        print("  matplotlib not installed.")
        print("  Run: pip install matplotlib")
        return

    out_path = str(csv_path).replace(".csv", "_analysis.png")

    fig = plt.figure(figsize=(12, 9), facecolor="#0d1117")
    gs  = gridspec.GridSpec(3, 1, hspace=0.45)

    C_TEMP   = "#ff6b6b"
    C_POT    = "#4ecdc4"
    C_CORR   = "#ffd93d"
    C_GRID   = "#21262d"
    BG       = "#0d1117"
    PANEL_BG = "#161b22"
    C_AXIS   = "#8b949e"

    t = results["timestamps_rel"]

    def style_ax(ax, title):
        ax.set_facecolor(PANEL_BG)
        ax.set_title(title, color="white", fontsize=11, pad=8)
        ax.tick_params(colors=C_AXIS)
        ax.spines[:].set_color(C_GRID)
        ax.grid(True, color=C_GRID, linewidth=0.6)
        ax.xaxis.label.set_color(C_AXIS)
        ax.yaxis.label.set_color(C_AXIS)

    # Panel 1: Raw signals
    ax1   = fig.add_subplot(gs[0])
    ax1_r = ax1.twinx()
    ax1.plot(t, results["temp"], color=C_TEMP, lw=1.5, label="Temp (°C)")
    ax1_r.plot(t, results["pot"], color=C_POT, lw=1.2, alpha=0.85, label="Pot (%)")
    style_ax(ax1, "Raw Signals Over Time")
    ax1.set_xlabel("Time (s)")
    ax1.set_ylabel("Temperature (°C)", color=C_TEMP)
    ax1_r.set_ylabel("Pot Position (%)", color=C_POT)
    ax1_r.tick_params(colors=C_AXIS)
    lines = [plt.Line2D([0],[0], color=C_TEMP, lw=2),
             plt.Line2D([0],[0], color=C_POT,  lw=2)]
    ax1.legend(lines, ["CPU Temp", "Pot Position"],
               facecolor="#21262d", edgecolor=C_GRID, labelcolor="white")

    # Panel 2: Normalised signals
    ax2 = fig.add_subplot(gs[1])
    ax2.plot(t, results["temp_z"], color=C_TEMP, lw=1.5, label="Temp (z-score)")
    ax2.plot(t, results["pot_z"],  color=C_POT,  lw=1.2, label="Pot (z-score)")
    ax2.axhline(0, color=C_GRID, lw=0.8, linestyle="--")
    style_ax(ax2, "Normalised Signals — Easier to Compare")
    ax2.set_xlabel("Time (s)")
    ax2.set_ylabel("Z-score")
    ax2.legend(facecolor="#21262d", edgecolor=C_GRID, labelcolor="white")

    # Panel 3: Cross-correlation
    ax3       = fig.add_subplot(gs[2])
    lag_times = results["lags"] / results["sample_rate_hz"]
    ax3.plot(lag_times, results["corr"], color=C_CORR, lw=1.5)
    ax3.axvline(results["latency_s"], color=C_TEMP, lw=2, linestyle="--",
                label=f"Peak lag = {results['latency_s']:.1f}s")
    ax3.axvline(0, color=C_GRID, lw=0.8)
    ax3.axhline(0, color=C_GRID, lw=0.8)
    style_ax(ax3, "Cross-Correlation: Pot Position → Temperature")
    ax3.set_xlabel("Lag (seconds)")
    ax3.set_ylabel("Correlation")
    ax3.legend(facecolor="#21262d", edgecolor=C_GRID, labelcolor="white")

    fig.suptitle("Pi Pico DAQ — Signal Analysis",
                 color="white", fontsize=14, y=0.98, fontweight="bold")

    plt.savefig(out_path, dpi=150, bbox_inches="tight", facecolor=BG)
    print(f"  Plot saved: {out_path}")
    plt.show()


# ── Entry point ───────────────────────────────────────────────────

def parse_args():
    parser = argparse.ArgumentParser(description="Pi Pico DAQ Analysis")
    parser.add_argument("csv_file", help="Path to the CSV file")
    parser.add_argument("--plot", action="store_true", help="Save and show a plot")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    if not Path(args.csv_file).exists():
        print(f"[ERROR] File not found: {args.csv_file}")
        raise SystemExit(1)

    print(f"\n[analyze.py] Loading data from: {args.csv_file}")
    data    = load_csv(args.csv_file)
    print(f"[analyze.py] Loaded {len(data['temp'])} samples")
    results = analyse(data)
    print_results(results, args.csv_file)

    if args.plot:
        plot_results(results, args.csv_file)

    print("Done.")