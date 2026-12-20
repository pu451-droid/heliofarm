#!/usr/bin/env python3
"""
HelioFarm digital twin — simulates one full day of an autonomous
solar-tracking + smart-irrigation node.

Model (deliberately simple, documented, and testable):
  * Sun elevation follows a sine arc between sunrise and sunset.
  * A single-axis tracker keeps the panel normal within a deadband of the
    sun azimuth; a fixed panel is simulated side-by-side for comparison.
  * Panel power = rated watts * irradiance factor * cos(incidence error).
  * Battery (Wh) integrates charge from the panel minus loads
    (controller idle draw + pump while irrigating), clamped 0..capacity.
  * Soil moisture (%) dries at a rate proportional to sun elevation
    (evapotranspiration proxy) and rises while the pump runs.
  * Irrigation uses hysteresis: pump ON below DRY_THRESHOLD,
    OFF above WET_THRESHOLD, with a max run-time safety cutoff and a
    minimum battery state-of-charge guard — mirroring the Arduino firmware.

Outputs: results/telemetry.csv, results/summary.txt, results/charts.png
(matplotlib if available).
"""
from __future__ import annotations

import csv
import math
import os
from dataclasses import dataclass, field

# --- configuration (mirrors firmware constants where applicable) ---
SUNRISE_H = 6.0
SUNSET_H = 18.5
PANEL_RATED_W = 20.0          # 20 W panel
BATTERY_WH = 84.0             # 12 V 7 Ah lead-acid / Li-ion equivalent
BATTERY_START_SOC = 0.55
IDLE_LOAD_W = 0.6             # Arduino + sensors + servo holding
PUMP_LOAD_W = 12.0            # small DC pump
DRY_THRESHOLD = 30.0          # % soil moisture -> start irrigation
WET_THRESHOLD = 55.0          # % soil moisture -> stop irrigation
MAX_PUMP_MINUTES = 20         # safety cutoff per irrigation event
MIN_SOC_FOR_PUMP = 0.20       # don't irrigate on a nearly-flat battery
SOIL_START = 42.0
DRYING_RATE = 2.2             # %/hour at peak sun
WETTING_RATE = 45.0           # %/hour while pump runs
TRACKER_DEADBAND_DEG = 4.0
STEP_MINUTES = 5


@dataclass
class State:
    battery_wh: float = BATTERY_WH * BATTERY_START_SOC
    soil_pct: float = SOIL_START
    panel_angle_deg: float = 0.0
    pump_on: bool = False
    pump_minutes_this_event: int = 0
    energy_tracked_wh: float = 0.0
    energy_fixed_wh: float = 0.0
    irrigation_events: int = 0
    pump_minutes_total: int = 0
    min_soc: float = BATTERY_START_SOC
    rows: list = field(default_factory=list)


def sun_elevation_factor(hour: float) -> float:
    """0 at night, 1 at solar noon (sine arc)."""
    if hour <= SUNRISE_H or hour >= SUNSET_H:
        return 0.0
    phase = (hour - SUNRISE_H) / (SUNSET_H - SUNRISE_H)
    return math.sin(math.pi * phase)


def sun_azimuth_deg(hour: float) -> float:
    """Panel tilt target: -60 deg (east) at sunrise to +60 deg (west)."""
    if hour <= SUNRISE_H:
        return -60.0
    if hour >= SUNSET_H:
        return 60.0
    phase = (hour - SUNRISE_H) / (SUNSET_H - SUNRISE_H)
    return -60.0 + 120.0 * phase


def panel_power_w(hour: float, panel_angle_deg: float) -> float:
    irr = sun_elevation_factor(hour)
    if irr == 0.0:
        return 0.0
    error = math.radians(sun_azimuth_deg(hour) - panel_angle_deg)
    return max(0.0, PANEL_RATED_W * irr * math.cos(error))


def step(state: State, hour: float) -> None:
    dt_h = STEP_MINUTES / 60.0

    # --- tracker: move only outside deadband (saves servo energy/wear) ---
    target = sun_azimuth_deg(hour)
    if abs(target - state.panel_angle_deg) > TRACKER_DEADBAND_DEG:
        # servo slews at most 6 deg per step
        delta = max(-6.0, min(6.0, target - state.panel_angle_deg))
        state.panel_angle_deg += delta

    # --- energy ---
    p_tracked = panel_power_w(hour, state.panel_angle_deg)
    p_fixed = panel_power_w(hour, 0.0)
    state.energy_tracked_wh += p_tracked * dt_h
    state.energy_fixed_wh += p_fixed * dt_h

    # --- irrigation control (hysteresis + safety, mirrors firmware) ---
    soc = state.battery_wh / BATTERY_WH
    if not state.pump_on:
        if state.soil_pct < DRY_THRESHOLD and soc > MIN_SOC_FOR_PUMP:
            state.pump_on = True
            state.pump_minutes_this_event = 0
            state.irrigation_events += 1
    else:
        state.pump_minutes_this_event += STEP_MINUTES
        state.pump_minutes_total += STEP_MINUTES
        if (state.soil_pct >= WET_THRESHOLD
                or state.pump_minutes_this_event >= MAX_PUMP_MINUTES
                or soc <= MIN_SOC_FOR_PUMP):
            state.pump_on = False

    # --- soil moisture balance ---
    drying = DRYING_RATE * sun_elevation_factor(hour) * dt_h
    wetting = WETTING_RATE * dt_h if state.pump_on else 0.0
    state.soil_pct = max(5.0, min(95.0, state.soil_pct - drying + wetting))

    # --- battery balance ---
    load_w = IDLE_LOAD_W + (PUMP_LOAD_W if state.pump_on else 0.0)
    state.battery_wh = max(0.0, min(BATTERY_WH,
                                     state.battery_wh + (p_tracked - load_w) * dt_h))
    state.min_soc = min(state.min_soc, state.battery_wh / BATTERY_WH)

    state.rows.append({
        "hour": round(hour, 3),
        "sun_factor": round(sun_elevation_factor(hour), 3),
        "panel_angle_deg": round(state.panel_angle_deg, 1),
        "power_tracked_w": round(p_tracked, 2),
        "power_fixed_w": round(p_fixed, 2),
        "battery_soc_pct": round(100 * state.battery_wh / BATTERY_WH, 1),
        "soil_moisture_pct": round(state.soil_pct, 1),
        "pump_on": int(state.pump_on),
    })


def run_day() -> State:
    state = State()
    steps = int(24 * 60 / STEP_MINUTES)
    for i in range(steps):
        step(state, i * STEP_MINUTES / 60.0)
    return state


def main() -> None:
    state = run_day()
    gain = (100 * (state.energy_tracked_wh - state.energy_fixed_wh)
            / state.energy_fixed_wh) if state.energy_fixed_wh else 0.0
    summary = (
        "HelioFarm digital-twin — 24 h simulation summary\n"
        "================================================\n"
        f"Panel: {PANEL_RATED_W:.0f} W, single-axis tracker vs fixed mount\n"
        f"Energy harvested (tracked): {state.energy_tracked_wh:.1f} Wh\n"
        f"Energy harvested (fixed)  : {state.energy_fixed_wh:.1f} Wh\n"
        f"Tracker gain              : {gain:.1f} %\n"
        f"Irrigation events         : {state.irrigation_events}\n"
        f"Pump run time             : {state.pump_minutes_total} min\n"
        f"Battery SoC start/end     : {BATTERY_START_SOC*100:.0f}% -> "
        f"{100*state.battery_wh/BATTERY_WH:.1f}%\n"
        f"Battery SoC minimum       : {state.min_soc*100:.1f}%\n"
        f"Soil moisture end of day  : {state.soil_pct:.1f}%\n"
    )
    print(summary)

    out_dir = os.path.join(os.path.dirname(__file__), "..", "results")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "telemetry.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(state.rows[0].keys()))
        writer.writeheader()
        writer.writerows(state.rows)
    with open(os.path.join(out_dir, "summary.txt"), "w") as f:
        f.write(summary)

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        h = [r["hour"] for r in state.rows]
        fig, axes = plt.subplots(3, 1, figsize=(10, 9), sharex=True)
        axes[0].plot(h, [r["power_tracked_w"] for r in state.rows], label="Tracked")
        axes[0].plot(h, [r["power_fixed_w"] for r in state.rows], label="Fixed")
        axes[0].set_ylabel("Panel power (W)"); axes[0].legend(); axes[0].grid(alpha=.3)
        axes[0].set_title("HelioFarm digital twin — 24 h simulation")
        axes[1].plot(h, [r["battery_soc_pct"] for r in state.rows], color="tab:green")
        axes[1].set_ylabel("Battery SoC (%)"); axes[1].grid(alpha=.3)
        axes[2].plot(h, [r["soil_moisture_pct"] for r in state.rows], color="tab:brown")
        axes[2].axhline(DRY_THRESHOLD, ls="--", color="red", label="Dry threshold")
        axes[2].axhline(WET_THRESHOLD, ls="--", color="blue", label="Wet threshold")
        axes[2].set_ylabel("Soil moisture (%)"); axes[2].set_xlabel("Hour of day")
        axes[2].legend(); axes[2].grid(alpha=.3)
        fig.tight_layout()
        fig.savefig(os.path.join(out_dir, "charts.png"), dpi=150)
        print("Wrote results/telemetry.csv, results/summary.txt, results/charts.png")
    except ImportError:
        print("matplotlib not available — wrote CSV + summary only")


if __name__ == "__main__":
    main()
