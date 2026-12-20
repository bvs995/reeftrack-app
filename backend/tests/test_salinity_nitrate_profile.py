"""Salinidad en una sola unidad, límite de nitrato según el perfil y plan de cambios de agua."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.analytics import calculate_predictions, water_change_plan
from backend.marine_profiles import get_marine_profile
from backend.models import MeasurementCreate, salinity_to_sg
from backend.stability import compute_stability

FIELDS = [
    "salinity", "salinity_ppt", "temperature", "ph", "ammonia_ppm", "nitrite_ppm", "nitrate_ppm",
    "alkalinity_dkh", "phosphate_ppm", "calcium_ppm", "magnesium_ppm", "gh_dgh", "kit", "is_camera_scan",
]


def _m(ts=None, **kw):
    data = {f: None for f in FIELDS}
    data.update(kw)
    return SimpleNamespace(timestamp=ts or datetime.now(timezone.utc).replace(tzinfo=None), **data)


# --- Salinidad -------------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [(35, 1.0264), (33.0, 1.0249), (1.025, 1.025), (None, None)])
def test_salinity_to_sg(raw, expected):
    assert salinity_to_sg(raw) == expected


def test_measurement_create_stores_ppt_as_sg():
    m = MeasurementCreate(salinity_ppt=35.0)
    assert m.salinity == pytest.approx(1.0264)
    assert m.salinity_ppt == pytest.approx(1.0264)
    m2 = MeasurementCreate(salinity=1.024)
    assert m2.salinity == 1.024


def test_stability_treats_ppt_like_sg():
    """El mismo agua anotada en ppt o en SG debe dar el mismo puntaje (antes 35 daba 'fuera de rango')."""
    p = get_marine_profile("fish_only")
    vis = {k: True for k in p["targets"]}
    base = dict(temperature=25, ph=8.1, ammonia_ppm=0, nitrite_ppm=0, nitrate_ppm=10,
                alkalinity_dkh=8, phosphate_ppm=0.05)
    sg = compute_stability([_m(salinity=1.0235, **base)], p["targets"], vis)
    ppt = compute_stability([_m(salinity=31.0, **base)], p["targets"], vis)  # 31 ppt ≈ 1.0234
    assert ppt["caps"] == []
    assert abs(sg["score"] - ppt["score"]) <= 2


# --- Plan de cambios de agua -----------------------------------------------------------------

def test_plan_single_small_change():
    assert water_change_plan(28, 24) == (15, 1)   # hace falta ~14 % -> 15 %


def test_plan_never_one_big_change():
    pct, count = water_change_plan(80, 24)
    assert pct == 25
    assert count == 5                            # 80 * 0.75^5 ≈ 19 ppm
    assert 80 * (0.75 ** count) <= 24 < 80 * (0.75 ** (count - 1))


def test_plan_already_below_goal():
    assert water_change_plan(10, 24) == (15, 1)


# --- Nitrato según el perfil -----------------------------------------------------------------

def test_fowlr_uses_profile_limit_not_20():
    """En solo peces el máximo es 30 ppm: 25 ppm no es una urgencia."""
    targets = get_marine_profile("fish_only")["targets"]
    pred = calculate_predictions([_m(nitrate_ppm=25.0)], targets)
    wc = pred.water_change_prediction
    assert wc.threshold_ppm == 30.0
    assert wc.urgency != "immediate"
    assert not any("Nitrato" in a for a in pred.active_alerts)


def test_fowlr_high_nitrate_gets_multi_change_plan():
    targets = get_marine_profile("fish_only")["targets"]
    pred = calculate_predictions([_m(nitrate_ppm=80.0)], targets)
    wc = pred.water_change_prediction
    assert wc.urgency == "immediate"
    assert wc.suggested_percentage == 25
    assert wc.suggested_changes_count == 5
    assert wc.target_ppm == 24.0
    assert "límite de tu perfil (30 ppm)" in wc.message
    assert "5 cambios de agua del 25%" in wc.message


def test_sps_limit_is_stricter():
    targets = get_marine_profile("sps_reef")["targets"]
    pred = calculate_predictions([_m(nitrate_ppm=8.0)], targets)
    wc = pred.water_change_prediction
    assert wc.threshold_ppm == 5.0
    assert wc.urgency == "immediate"
    assert wc.target_ppm == 3.0                  # centro del rango 1–5: los corales necesitan algo de nitrato


def test_trend_path_also_uses_plan():
    targets = get_marine_profile("fish_only")["targets"]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    ms = [_m(ts=now - timedelta(days=d), nitrate_ppm=v) for d, v in ((6, 50.0), (3, 60.0), (0, 70.0))]
    wc = calculate_predictions(ms, targets).water_change_prediction
    assert wc.urgency == "immediate"
    assert wc.suggested_changes_count == 4       # 70 -> 24: 70 * 0.75^4 ≈ 22


def test_without_profile_keeps_old_default():
    wc = calculate_predictions([_m(nitrate_ppm=25.0)]).water_change_prediction
    assert wc.threshold_ppm == 20.0
    assert wc.urgency == "immediate"
