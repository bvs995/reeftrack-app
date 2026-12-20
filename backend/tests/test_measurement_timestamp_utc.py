"""measurements.timestamp se guarda sin zona (UTC): la respuesta debe llevar la zona."""
from datetime import datetime, timezone, timedelta

from backend.models import MeasurementResponse, as_utc


def test_naive_timestamp_is_serialized_as_utc():
    r = MeasurementResponse(id=1, tank_id=1, timestamp=datetime(2026, 12, 19, 23, 38))
    assert r.model_dump_json().count('"2026-12-19T23:38:00Z"') + r.model_dump_json().count('"2026-12-19T23:38:00+00:00"') == 1


def test_aware_timestamp_is_kept():
    mx = timezone(timedelta(hours=-6))
    dt = datetime(2026, 12, 19, 17, 38, tzinfo=mx)
    assert as_utc(dt) is dt
    assert as_utc(None) is None
