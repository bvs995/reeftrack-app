"""Una lectura de nitrato por encima del límite debe alertar aunque haya menos de 3 mediciones."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from backend.analytics import analyze_nitrate_accumulation


def _m(value, days_ago=0):
    return SimpleNamespace(
        nitrate_ppm=value,
        timestamp=datetime.now(timezone.utc) - timedelta(days=days_ago),
        kit=None,
        is_camera_scan=False,
    )


def test_single_high_reading_is_immediate():
    pred, alert = analyze_nitrate_accumulation([_m(160.0)], threshold_ppm=20.0)
    assert pred.urgency == "immediate"
    assert pred.current_nitrate_ppm == 160.0
    assert pred.suggested_percentage == 25
    assert alert and "160" in alert


def test_two_high_readings_are_immediate():
    pred, alert = analyze_nitrate_accumulation([_m(150.0, 3), _m(160.0)], threshold_ppm=20.0)
    assert pred.urgency == "immediate"
    assert alert is not None


def test_single_low_reading_still_needs_more_data():
    pred, alert = analyze_nitrate_accumulation([_m(5.0)], threshold_ppm=20.0)
    assert pred.urgency == "insufficient_data"
    assert alert is None


def test_reading_at_threshold_is_immediate():
    pred, _ = analyze_nitrate_accumulation([_m(20.0)], threshold_ppm=20.0)
    assert pred.urgency == "immediate"
