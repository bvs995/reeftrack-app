"""Amoníaco libre (NH3) y rango ideal / aceptable de los perfiles."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.ammonia import free_ammonia, free_ammonia_fraction
from backend.marine_profiles import alert_bounds, evaluate_marine_alerts, get_marine_profile
from backend.stability import compute_stability

FIELDS = [
    "salinity", "salinity_ppt", "temperature", "ph", "ammonia_ppm", "nitrite_ppm", "nitrate_ppm",
    "alkalinity_dkh", "phosphate_ppm", "calcium_ppm", "magnesium_ppm", "gh_dgh", "kit", "is_camera_scan",
]


def _m(**kw):
    data = {f: None for f in FIELDS}
    data.update(kw)
    return SimpleNamespace(timestamp=datetime.now(timezone.utc).replace(tzinfo=None), **data)


def _row(res, key):
    return next(r for r in res["rows"] if r["parameter"] == key)


# --- NH3 libre --------------------------------------------------------------------------------

def test_free_fraction_reference_values():
    # Tablas de Emerson en agua dulce: ~8.3 % a pH 8.2 / 25 °C, ~5.4 % a pH 8.0 y ~0.57 % a pH 7.0
    assert free_ammonia_fraction(8.2, 25) == pytest.approx(0.0827, abs=0.003)
    assert free_ammonia_fraction(8.0, 25) == pytest.approx(0.0538, abs=0.003)
    assert free_ammonia_fraction(7.0, 25) == pytest.approx(0.0057, abs=0.0005)
    assert free_ammonia_fraction(8.2, 25, marine=True) < free_ammonia_fraction(8.2, 25)


def test_free_ammonia_needs_ph_and_temp():
    assert free_ammonia(0.5, None, 25) is None
    assert free_ammonia(0.5, 7.0, None) is None
    assert free_ammonia(None, 7.0, 25) is None
    assert free_ammonia(0.5, 7.0, 25) == pytest.approx(0.0028, abs=0.0003)


def test_planted_acidic_total_ammonia_is_not_alarming():
    """0.25 ppm de total en un plantado a pH 6.6 es ~0.0006 ppm libre: dentro del límite de 0.02."""
    p = get_marine_profile("planted")
    vis = {k: True for k in p["targets"]}
    res = compute_stability([_m(ammonia_ppm=0.25, ph=6.6, temperature=24)], p["targets"], vis)
    row = _row(res, "ammonia")
    assert row["evaluated_as"] == "free_nh3"
    assert row["free_nh3"] < 0.002
    assert row["status"] == "en_rango"
    assert not any("Amoníaco" in c for c in res["caps"])


def test_planted_without_ph_falls_back_to_total():
    p = get_marine_profile("planted")
    vis = {k: True for k in p["targets"]}
    row = _row(compute_stability([_m(ammonia_ppm=0.25)], p["targets"], vis), "ammonia")
    assert "evaluated_as" not in row
    assert row["status"] == "fuera"            # sin pH no se puede saber: se toma el total (prudente)


def test_freshwater_high_ph_still_alarms():
    p = get_marine_profile("freshwater")
    vis = {k: True for k in p["targets"]}
    row = _row(compute_stability([_m(ammonia_ppm=1.0, ph=7.8, temperature=27)], p["targets"], vis), "ammonia")
    assert row["free_nh3"] > 0.02
    assert row["status"] == "fuera"


def test_marine_shows_free_but_judges_total():
    p = get_marine_profile("fish_only")
    vis = {k: True for k in p["targets"]}
    row = _row(compute_stability([_m(ammonia_ppm=0.25, ph=8.2, temperature=25)], p["targets"], vis), "ammonia")
    assert row["free_nh3"] == pytest.approx(0.25 * free_ammonia_fraction(8.2, 25, marine=True), abs=1e-4)
    assert "evaluated_as" not in row
    assert row["status"] == "fuera"


def test_planted_alerts_use_free_ammonia():
    p = get_marine_profile("planted")
    alerts = evaluate_marine_alerts("planted", {"ammonia": 0.25, "ph": 6.6, "temperature": 24}, [])
    assert not any(a.get("parameter") == "ammonia" and a.get("rule") == "parameter_interval_target" for a in alerts)
    alerts_hi = evaluate_marine_alerts("freshwater", {"ammonia": 1.0, "ph": 7.8, "temperature": 27}, [])
    assert any(a.get("parameter") == "ammonia" for a in alerts_hi)


# --- Ideal / aceptable ------------------------------------------------------------------------

def test_every_acceptable_range_contains_ideal():
    for key in ("fish_only", "soft_reef", "lps_reef", "mixed_reef", "sps_reef", "freshwater", "planted"):
        for param, spec in get_marine_profile(key)["targets"].items():
            if "ok_min" in spec:
                assert spec["ok_min"] <= spec["min"] <= spec["max"] <= spec["ok_max"], (key, param)


def test_alert_bounds_prefers_acceptable():
    assert alert_bounds({"min": 8.0, "max": 8.5, "ok_min": 7.0, "ok_max": 10.0}) == (7.0, 10.0)
    assert alert_bounds({"min": 0.0, "max": 0.0}) == (0.0, 0.0)


def test_mixed_reef_kh_in_acceptable_is_not_out_of_range():
    """KH 9.0 en arrecife mixto (ideal 8.0–8.5): antes 'fuera'; ahora 'aceptable', sin alerta."""
    p = get_marine_profile("mixed_reef")
    vis = {k: True for k in p["targets"]}
    row = _row(compute_stability([_m(alkalinity_dkh=9.5)], p["targets"], vis), "kh")
    assert row["status"] == "aceptable"
    assert 60 <= row["range_score"] <= 80
    alerts = evaluate_marine_alerts("mixed_reef", {"kh": 9.5}, [])
    assert not any(a.get("parameter") == "kh" and a.get("rule") == "parameter_interval_target" for a in alerts)


def test_sps_daily_ph_swing_is_fine():
    """pH 8.05 de madrugada en SPS: aceptable, no fuera de rango."""
    p = get_marine_profile("sps_reef")
    vis = {k: True for k in p["targets"]}
    row = _row(compute_stability([_m(ph=8.05)], p["targets"], vis), "ph")
    assert row["status"] in ("en_margen", "aceptable")


def test_beyond_acceptable_is_out_of_range():
    p = get_marine_profile("mixed_reef")
    vis = {k: True for k in p["targets"]}
    row = _row(compute_stability([_m(alkalinity_dkh=12.5)], p["targets"], vis), "kh")
    assert row["status"] == "fuera"
    assert row["range_score"] < 55
