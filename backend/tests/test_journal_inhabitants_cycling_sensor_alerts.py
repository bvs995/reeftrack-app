"""
Bitácora, habitantes, modo ciclado y alertas del sensor en vivo.
"""
import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.cycling import cycle_status
from backend.database import SessionLocal
from backend.main import app, auth_attempts
from backend.models import SensorDevice, SensorReading, Tank
from backend.sensor_alerts import check_all_offline_sensors, evaluate_sensor_alerts, notify_sensor_alerts

client = TestClient(app)


def _user():
    auth_attempts.clear()
    res = client.post("/api/auth/register",
                      json={"email": f"journal_{time.time_ns()}@example.test", "password": "Prueba#2026x"})
    assert res.status_code in (200, 201), res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    tanks = client.get("/api/tanks", headers=headers).json()
    tank_id = (tanks.get("items") if isinstance(tanks, dict) else tanks)[0]["id"]
    return headers, tank_id


# ------------------------------------------------------------------ bitácora

def test_events_crud_and_ownership():
    headers, tank_id = _user()
    res = client.post(f"/api/tanks/{tank_id}/events", headers=headers,
                      json={"category": "dosing", "title": "Dosis de calcio", "notes": "10 ml"})
    assert res.status_code == 201, res.text
    ev = res.json()
    assert ev["category"] == "dosing" and ev["occurred_at"].endswith(("Z", "+00:00"))

    listed = client.get(f"/api/tanks/{tank_id}/events", headers=headers).json()
    assert [e["id"] for e in listed] == [ev["id"]]

    other, other_tank = _user()
    assert client.get(f"/api/tanks/{tank_id}/events", headers=other).status_code == 404
    assert client.delete(f"/api/tanks/{tank_id}/events/{ev['id']}", headers=other).status_code == 404
    assert client.delete(f"/api/tanks/{other_tank}/events/{ev['id']}", headers=other).status_code == 404

    assert client.delete(f"/api/tanks/{tank_id}/events/{ev['id']}", headers=headers).status_code == 204
    assert client.get(f"/api/tanks/{tank_id}/events", headers=headers).json() == []


def test_event_rejects_bad_category_and_far_future_date():
    headers, tank_id = _user()
    assert client.post(f"/api/tanks/{tank_id}/events", headers=headers,
                       json={"category": "fiesta", "title": "x"}).status_code in (400, 422)
    future = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
    assert client.post(f"/api/tanks/{tank_id}/events", headers=headers,
                       json={"title": "x", "occurred_at": future}).status_code == 422


# ------------------------------------------------------------------ habitantes

def test_inhabitants_add_remove_and_log_to_journal():
    headers, tank_id = _user()
    res = client.post(f"/api/tanks/{tank_id}/inhabitants", headers=headers,
                      json={"kind": "fish", "name": "Pez payaso", "quantity": 2})
    assert res.status_code == 201, res.text
    inh = res.json()

    res = client.post(f"/api/tanks/{tank_id}/inhabitants/{inh['id']}/remove", headers=headers,
                      json={"reason": "died"})
    assert res.status_code == 200 and res.json()["removed_reason"] == "died"

    assert client.get(f"/api/tanks/{tank_id}/inhabitants", headers=headers).json() == []
    all_ = client.get(f"/api/tanks/{tank_id}/inhabitants?include_removed=true", headers=headers).json()
    assert len(all_) == 1

    titles = [e["title"] for e in client.get(f"/api/tanks/{tank_id}/events", headers=headers).json()]
    assert "Nuevo pez: 2 × Pez payaso" in titles and "Murió: Pez payaso" in titles

    other, _ = _user()
    assert client.delete(f"/api/tanks/{tank_id}/inhabitants/{inh['id']}", headers=other).status_code == 404
    assert client.delete(f"/api/tanks/{tank_id}/inhabitants/{inh['id']}", headers=headers).status_code == 204


# ------------------------------------------------------------------ modo ciclado

def _m(ts, ammonia=None, nitrite=None, nitrate=None):
    return SimpleNamespace(timestamp=ts, ammonia=ammonia, nitrite=nitrite, nitrate=nitrate)


def test_cycle_stages():
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    tank = SimpleNamespace(cycling_started_at=start, cycling_completed_at=None)
    now = start + timedelta(days=20)
    d = lambda n: start + timedelta(days=n)

    assert cycle_status(SimpleNamespace(cycling_started_at=None), [], now) is None
    assert cycle_status(tank, [], now)["stage"] == "sin_datos"
    assert cycle_status(tank, [_m(d(3), 2.0, 0.0)], now)["stage"] == "amoniaco"
    assert cycle_status(tank, [_m(d(3), 2.0, 0.0), _m(d(10), 0.5, 2.0)], now)["stage"] == "nitrito"
    assert cycle_status(tank, [_m(d(18), 0, 0)], now)["stage"] == "confirmar"
    # Dos ceros muy seguidos (menos de ~2 días) todavía no confirman
    assert cycle_status(tank, [_m(d(18), 0, 0), _m(d(18) + timedelta(hours=12), 0, 0)], now)["stage"] == "confirmar"
    assert cycle_status(tank, [_m(d(16), 0, 0), _m(d(18), 0, 0)], now)["stage"] == "casi"
    done = cycle_status(tank, [_m(d(16), 0, 0, 10), _m(d(18), 0, 0)], now)
    assert done["stage"] == "listo" and done["ready"] is True
    # Mediciones de antes del inicio del ciclado no cuentan
    assert cycle_status(tank, [_m(d(-30), 0, 0, 10), _m(d(-28), 0, 0, 10)], now)["stage"] == "sin_datos"


def test_cycling_endpoints_and_stability_label():
    headers, tank_id = _user()
    assert client.get(f"/api/tanks/{tank_id}/cycling", headers=headers).json()["active"] is False
    res = client.post(f"/api/tanks/{tank_id}/cycling/start", headers=headers)
    assert res.status_code == 200 and res.json()["active"] is True

    client.post("/api/measurements", headers=headers,
                json={"tank_id": tank_id, "ammonia": 2.0, "nitrite": 0.1, "nitrate": 0, "temperature": 25.5})
    analytics = client.get(f"/api/tanks/{tank_id}/analytics", headers=headers).json()
    assert analytics["cycling"]["stage"] == "amoniaco"
    assert analytics["stability"]["label"] == "Ciclando"

    res = client.post(f"/api/tanks/{tank_id}/cycling/complete", headers=headers).json()
    assert res["active"] is False and res["completed_at"]
    assert client.get(f"/api/tanks/{tank_id}/analytics", headers=headers).json()["cycling"] is None


# ------------------------------------------------------------------ alertas del sensor

def _sensor(temps, levels=None, minutes_ago=0, calibrated=True, ph=8.2, base_levels=None):
    """Crea usuario, acuario (perfil LPS: 23.5–27 °C aceptable), sensor y lecturas en la base."""
    headers, tank_id = _user()
    res = client.post("/api/devices", headers=headers, json={"tank_id": tank_id, "name": "Sensor"})
    device_id = res.json()["id"]
    now = datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        dev = db.get(SensorDevice, device_id)
        tank = db.get(Tank, tank_id)
        for i, lv in enumerate(base_levels or []):
            db.add(SensorReading(device_id=dev.id, tank_id=tank_id, user_id=dev.user_id,
                                 recorded_at=now - timedelta(hours=30) + timedelta(minutes=5 * i),
                                 temperature=25.0, level_cm=lv))
        for i, t in enumerate(temps):
            db.add(SensorReading(device_id=dev.id, tank_id=tank_id, user_id=dev.user_id,
                                 recorded_at=now - timedelta(minutes=minutes_ago + 5 * (len(temps) - 1 - i)),
                                 temperature=t, ph=ph, ph_calibrated=calibrated,
                                 level_cm=(levels[i] if levels else None)))
        dev.last_seen_at = now - timedelta(minutes=minutes_ago)
        db.commit()
        return headers, tank_id, device_id
    finally:
        db.close()


def _alerts(device_id, tank_id, now=None):
    db = SessionLocal()
    try:
        return [a["kind"] for a in evaluate_sensor_alerts(db, db.get(SensorDevice, device_id), db.get(Tank, tank_id), now)]
    finally:
        db.close()


def test_temperature_alert_needs_three_consecutive_readings():
    _, tank_id, dev = _sensor([25.0, 28.5, 28.6])
    assert _alerts(dev, tank_id) == []
    _, tank_id, dev = _sensor([28.4, 28.5, 28.6])
    assert _alerts(dev, tank_id) == ["temp_high"]
    _, tank_id, dev = _sensor([22.0, 21.9, 21.8])
    assert _alerts(dev, tank_id) == ["temp_low"]


def test_ph_alert_only_when_probe_is_calibrated():
    _, tank_id, dev = _sensor([25, 25, 25], ph=7.5, calibrated=False)
    assert _alerts(dev, tank_id) == []
    _, tank_id, dev = _sensor([25, 25, 25], ph=7.5, calibrated=True)
    assert _alerts(dev, tank_id) == ["ph"]


def test_level_drop_against_recent_baseline():
    # level_cm = distancia al agua: si sube 3 cm, el agua bajó 3 cm
    _, tank_id, dev = _sensor([25, 25, 25], levels=[13.0, 13.1, 13.2], base_levels=[10.0] * 40)
    assert _alerts(dev, tank_id) == ["level_low"]
    _, tank_id, dev = _sensor([25, 25, 25], levels=[10.5, 10.6, 10.4], base_levels=[10.0] * 40)
    assert _alerts(dev, tank_id) == []
    # Sin historia suficiente no se juzga
    _, tank_id, dev = _sensor([25, 25, 25], levels=[13.0, 13.1, 13.2], base_levels=[10.0] * 5)
    assert _alerts(dev, tank_id) == []


def test_offline_alert_and_in_app_bell():
    headers, tank_id, dev = _sensor([25, 25, 25], minutes_ago=45)
    assert _alerts(dev, tank_id) == ["offline"]
    bell = client.get(f"/api/tanks/{tank_id}/analytics", headers=headers).json()["alerts"]
    assert any(a["kind"] == "sensor" and a["title"] == "El sensor no envía datos" for a in bell)


def test_push_is_rate_limited_and_resets_when_alert_clears():
    _, tank_id, dev = _sensor([28.4, 28.5, 28.6])
    with patch("backend.push_service.send_push_to_user", return_value=1) as push:
        db = SessionLocal()
        try:
            d, t = db.get(SensorDevice, dev), db.get(Tank, tank_id)
            now = datetime.now(timezone.utc)
            assert notify_sensor_alerts(db, d, t, now) == 1
            assert notify_sensor_alerts(db, d, t, now + timedelta(minutes=10)) == 0, "no repetir antes de 3 h"
            assert "temp_high" in json.loads(d.alert_state)
            # Sigue activa 3 h después (el sensor siguió mandando): se vuelve a avisar
            d.last_seen_at = now + timedelta(hours=3, minutes=1)
            assert notify_sensor_alerts(db, d, t, now + timedelta(hours=3, minutes=1)) == 1
            # La alerta se resuelve: el estado se limpia
            db.add(SensorReading(device_id=d.id, tank_id=t.id, user_id=d.user_id,
                                 recorded_at=datetime.now(timezone.utc) + timedelta(minutes=1), temperature=25.0))
            db.commit()
            notify_sensor_alerts(db, d, t, now + timedelta(hours=3, minutes=2))
            assert d.alert_state is None
        finally:
            db.close()
    assert push.call_count == 2


def test_cron_checks_offline_sensors_and_requires_secret():
    _sensor([25, 25, 25], minutes_ago=60)
    assert client.post("/api/cron/sensor-check").status_code == 401
    with patch("backend.push_service.send_push_to_user", return_value=1):
        db = SessionLocal()
        try:
            summary = check_all_offline_sensors(db)
        finally:
            db.close()
    assert summary["checked"] >= 1


def test_reading_ingest_still_works_when_alerts_fail():
    headers, tank_id = _user()
    created = client.post("/api/devices", headers=headers, json={"tank_id": tank_id, "name": "S"}).json()
    with patch("backend.routers.devices.notify_sensor_alerts", side_effect=RuntimeError("boom")):
        res = client.post("/api/device/readings", headers={"Authorization": f"Bearer {created['token']}"},
                          json={"temperature": 25.1})
    assert res.status_code == 201
