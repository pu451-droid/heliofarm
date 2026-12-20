import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "simulator"))
import heliofarm_sim as sim


def test_sun_factor_bounds():
    assert sim.sun_elevation_factor(0) == 0.0
    assert sim.sun_elevation_factor(23) == 0.0
    noon = (sim.SUNRISE_H + sim.SUNSET_H) / 2
    assert abs(sim.sun_elevation_factor(noon) - 1.0) < 1e-9


def test_azimuth_sweeps_east_to_west():
    assert sim.sun_azimuth_deg(sim.SUNRISE_H) == -60.0
    assert sim.sun_azimuth_deg(sim.SUNSET_H) == 60.0
    assert sim.sun_azimuth_deg(12.25) == 0.0


def test_tracked_beats_fixed_over_day():
    s = sim.run_day()
    assert s.energy_tracked_wh > s.energy_fixed_wh > 0


def test_battery_never_out_of_range():
    s = sim.run_day()
    assert all(0.0 <= r["battery_soc_pct"] <= 100.0 for r in s.rows)
    assert s.min_soc > 0.0


def test_irrigation_hysteresis_and_safety():
    s = sim.run_day()
    assert s.irrigation_events >= 1
    # no single event may exceed the safety cutoff: total pump minutes
    # bounded by events * max minutes (plus one step granularity)
    assert s.pump_minutes_total <= s.irrigation_events * (
        sim.MAX_PUMP_MINUTES + sim.STEP_MINUTES)
    assert all(5.0 <= r["soil_moisture_pct"] <= 95.0 for r in s.rows)


def test_panel_power_zero_at_night():
    assert sim.panel_power_w(2.0, 0.0) == 0.0
    assert sim.panel_power_w(12.25, 0.0) > 0.0
