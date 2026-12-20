# 🌱 HelioFarm — Autonomous Solar-Tracking Smart Irrigation Node

**By Puneet Singh** · ECE undergraduate, Shiv Nadar University · [GitHub](https://github.com/pu451-droid) · [LinkedIn](https://www.linkedin.com/in/puneet-singh-9a2943311/)

HelioFarm combines two of my science-fair projects — an Arduino solar tracker and an automatic irrigation system — into one autonomous, solar-powered field node, plus a **Python digital twin** that simulates a full day of operation before you ever put hardware in soil.

![HelioFarm in the field (concept render)](assets/hero-field.webp)

> Status: prototype design + working, tested simulation. Hardware firmware is written and syntax-checked; field deployment is on the roadmap. Images are concept renders of the design.

## How it works

1. **Solar tracking** — Two LDRs (east/west) sense where the sun is. The Arduino tilts the panel with a servo only when the LDR difference exceeds a deadband, so it doesn't jitter or waste energy. At night the panel parks flat.
2. **Smart irrigation** — A soil-moisture sensor is averaged and calibrated to %. The pump (via relay) turns **on below 30%** moisture and **off above 55%** (hysteresis, so it doesn't chatter), with a **20-minute hard safety cutoff** and a **low-battery guard** so it never drains the pack.
3. **Energy autonomy** — A 20 W panel charges an 84 Wh (12 V 7 Ah) battery that runs the controller and pump. Battery voltage is monitored through a divider.
4. **Telemetry** — Firmware streams 1 Hz CSV over serial: `t_ms,ldr_e,ldr_w,servo_deg,soil_pct,battery_v,pump_on`.
5. **Digital twin** — `simulator/heliofarm_sim.py` mirrors the firmware constants and simulates sun position, tracked vs fixed panel yield, battery state-of-charge, soil drying, and irrigation events over 24 h. `dashboard/index.html` visualises the same model live in a browser — no build step.

![Electronics close-up (concept render)](assets/electronics-closeup.webp)

## Architecture

```mermaid
flowchart LR
    SUN[☀️ Sun] --> PANEL[20W solar panel<br/>servo tilt]
    LDR[E/W LDRs] --> MCU[Arduino Uno<br/>heliofarm.ino]
    SOIL[Soil moisture<br/>sensor] --> MCU
    BATT[12V 7Ah battery<br/>voltage divider] --> MCU
    MCU --> SERVO[Servo<br/>panel tracking]
    MCU --> RELAY[Relay] --> PUMP[DC pump<br/>drip irrigation]
    PANEL --> BATT
    MCU -->|1Hz CSV telemetry| TWIN[Python digital twin<br/>+ web dashboard]
```

## Simulation results (real output, 24 h run)

From `python3 simulator/heliofarm_sim.py` — full data in `results/telemetry.csv`, charts in `results/charts.png`:

| Metric | Value |
|---|---|
| Energy harvested, tracked panel | **159.0 Wh** |
| Energy harvested, fixed panel | 143.2 Wh |
| **Tracker gain** | **+11.0 %** |
| Irrigation events | 1 (20 min pump run, hit safety cutoff) |
| Battery SoC | 55% → 96.1% (min 50.6%) |
| Soil moisture, end of day | 39.5% |

![Simulation charts](results/charts.png)

![Desk setup with dashboard (concept render)](assets/desk-dashboard.webp)

## Wiring

| Component | Arduino pin | Notes |
|---|---|---|
| LDR east (+10 kΩ divider) | A0 | Faces east, shaded divider between the pair |
| LDR west (+10 kΩ divider) | A1 | Faces west |
| Soil moisture sensor (analog out) | A2 | Calibrate `SOIL_ADC_DRY/WET` in firmware |
| Battery voltage divider (100 kΩ / 27 kΩ) | A3 | 12 V → ~2.55 V at ADC |
| Servo signal | D9 | External 5 V supply recommended |
| Relay module IN | D7 | Pump on relay NO contact |
| Status LED | D13 | On while pumping |

## Bill of materials (approx. India prices)

| Item | Est. cost |
|---|---|
| Arduino Uno (clone) | ₹550 |
| 20 W solar panel | ₹1,400 |
| 12 V 7 Ah battery | ₹1,100 |
| MG996R servo | ₹350 |
| Soil moisture sensor | ₹120 |
| 2× LDR + resistors | ₹60 |
| Relay module | ₹90 |
| 12 V DC pump + drip tube | ₹450 |
| Frame, enclosure, wiring | ₹700 |
| **Total** | **≈ ₹4,820** |

## Run it

```bash
# Digital twin (Python 3, matplotlib optional for charts)
python3 simulator/heliofarm_sim.py

# Tests (6 tests: sun model, tracker gain, battery bounds, hysteresis safety)
python3 -m pytest tests/ -q   # or run the test functions directly

# Dashboard: just open dashboard/index.html in a browser

# Firmware: open firmware/heliofarm.ino in Arduino IDE, select Uno, upload
```

## Roadmap

- [ ] Bench-test firmware on real hardware, calibrate soil sensor
- [ ] Log a week of serial telemetry and compare against the twin
- [ ] ESP32 port with Wi-Fi telemetry (MQTT) + phone alerts
- [ ] Dual-axis tracking and MPPT charge controller
- [ ] Field trial on a home garden plot

## License

MIT — see [LICENSE](LICENSE).
