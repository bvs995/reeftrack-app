"""
Sensores AquaReef (ESP32): registro de dispositivos, recepción de lecturas con token propio
y consulta desde la app. Las lecturas no deben mezclarse con las mediciones manuales.
"""
import time
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.database import SessionLocal
from backend.main import app, auth_attempts
from backend.models import Measurement, SensorDevice, SensorReading

client = TestClient(app)


def _user():
    auth_attempts.clear()
    res = client.post("/api/auth/register",
                      json={"email": f"sensor_{time.time_ns()}@example.test", "password": "Prueba#2026x"})
    assert res.status_code in (200, 201), res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    tanks = client.get("/api/tanks", headers=headers).json()
    tank_id = (tanks.get("items") if isinstance(tanks, dict) else tanks)[0]["id"]
    return headers, tank_id


def _device(headers, tank_id, name="Sensor sala"):
    res = client.post("/api/devices", headers=headers, json={"tank_id": tank_id, "name": name})
    assert res.status_code == 201, res.text
    return res.json()


def _send(token, payload):
    return client.post("/api/device/readings", headers={"Authorization": f"Bearer {token}"}, json=payload)


def _allow_next_reading(device_id):
    """Simula que ya pasó el intervalo mínimo entre lecturas."""
    db = SessionLocal()
    try:
        d = db.get(SensorDevice, device_id)
        d.last_seen_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
    finally:
        db.close()


def test_create_device_shows_token_once_and_stores_only_its_hash():
    headers, tank_id = _user()
    created = _device(headers, tank_id)
    assert created["token"].startswith("arsd_") and len(created["token"]) > 40
    assert created["token"].startswith(created["token_prefix"])

    listed = client.get("/api/devices", headers=headers).json()
    assert [d["id"] for d in listed] == [created["id"]]
    assert "token" not in listed[0]

    db = SessionLocal()
    try:
        stored = db.get(SensorDevice, created["id"])
        assert stored.token_hash != created["token"] and len(stored.token_hash) == 64
    finally:
        db.close()


def test_cannot_register_device_on_someone_elses_tank():
    headers_a, _ = _user()
    _, tank_b = _user()
    res = client.post("/api/devices", headers=headers_a, json={"tank_id": tank_b})
    assert res.status_code == 404


def test_reading_requires_a_valid_device_token():
    assert client.post("/api/device/readings", json={"temperature": 25}).status_code == 401
    assert _send("arsd_inventado", {"temperature": 25}).status_code == 401
    headers, _ = _user()
    user_jwt = headers["Authorization"].split(" ", 1)[1]
    assert _send(user_jwt, {"temperature": 25}).status_code == 401, "el JWT del usuario no sirve como token de sensor"


def test_reading_is_stored_and_shown_as_latest_in_the_app():
    headers, tank_id = _user()
    dev = _device(headers, tank_id)
    res = _send(dev["token"], {"temperature": 25.4, "ph": 8.12, "ph_calibrated": True, "level_cm": 31.5})
    assert res.status_code == 201, res.text
    assert res.json()["next_report_in_s"] > 0

    data = client.get(f"/api/tanks/{tank_id}/sensor-readings", headers=headers).json()
    assert data["has_devices"] is True
    latest = data["latest"]
    assert latest["temperature"] == 25.4 and latest["ph"] == 8.12 and latest["level_cm"] == 31.5
    assert latest["ph_calibrated"] is True
    assert len(data["readings"]) == 1
    assert data["devices"][0]["last_seen_at"] is not None


def test_sensor_readings_do_not_become_manual_measurements():
    headers, tank_id = _user()
    dev = _device(headers, tank_id)
    db = SessionLocal()
    try:
        before = db.query(Measurement).filter(Measurement.tank_id == tank_id).count()
    finally:
        db.close()
    assert _send(dev["token"], {"temperature": 26.0, "ph": 8.2}).status_code == 201
    db = SessionLocal()
    try:
        assert db.query(Measurement).filter(Measurement.tank_id == tank_id).count() == before
    finally:
        db.close()


def test_too_frequent_readings_are_rejected():
    headers, tank_id = _user()
    dev = _device(headers, tank_id)
    assert _send(dev["token"], {"temperature": 25}).status_code == 201
    res = _send(dev["token"], {"temperature": 25})
    assert res.status_code == 429
    assert "Retry-After" in res.headers
    _allow_next_reading(dev["id"])
    assert _send(dev["token"], {"temperature": 25.1}).status_code == 201


def test_invalid_readings_are_rejected():
    headers, tank_id = _user()
    dev = _device(headers, tank_id)
    # La app responde 400 a los errores de validación (manejador propio en main.py).
    assert _send(dev["token"], {}).status_code == 400
    assert _send(dev["token"], {"ph": 20}).status_code == 400
    assert _send(dev["token"], {"temperature": 25, "extra": 1}).status_code == 400
    assert client.get("/api/devices", headers=headers).json()[0]["last_seen_at"] is None, \
        "una lectura rechazada no cuenta como contacto del sensor"


def test_revoked_device_token_stops_working_but_history_stays():
    headers, tank_id = _user()
    dev = _device(headers, tank_id)
    assert _send(dev["token"], {"temperature": 25}).status_code == 201
    assert client.delete(f"/api/devices/{dev['id']}", headers=headers).status_code == 200
    _allow_next_reading(dev["id"])
    assert _send(dev["token"], {"temperature": 25}).status_code == 401
    assert client.get("/api/devices", headers=headers).json() == []
    data = client.get(f"/api/tanks/{tank_id}/sensor-readings", headers=headers).json()
    assert data["latest"]["temperature"] == 25 and data["has_devices"] is False


def test_other_users_cannot_read_or_revoke_my_sensor():
    headers_a, tank_a = _user()
    headers_b, _ = _user()
    dev = _device(headers_a, tank_a)
    assert client.get(f"/api/tanks/{tank_a}/sensor-readings", headers=headers_b).status_code == 404
    assert client.delete(f"/api/devices/{dev['id']}", headers=headers_b).status_code == 404


def test_old_readings_are_purged_after_retention_period():
    headers, tank_id = _user()
    dev = _device(headers, tank_id)
    db = SessionLocal()
    try:
        db.add(SensorReading(device_id=dev["id"], tank_id=tank_id, user_id=db.get(SensorDevice, dev["id"]).user_id,
                             recorded_at=datetime.now(timezone.utc) - timedelta(days=120), temperature=20.0))
        db.commit()
    finally:
        db.close()
    assert _send(dev["token"], {"temperature": 25}).status_code == 201
    db = SessionLocal()
    try:
        temps = [r.temperature for r in db.query(SensorReading).filter(SensorReading.device_id == dev["id"])]
        assert temps == [25]
    finally:
        db.close()


def test_export_includes_sensors_without_tokens_and_account_deletion_removes_them():
    auth_attempts.clear()
    email = f"sensor_del_{time.time_ns()}@example.test"
    res = client.post("/api/auth/register", json={"email": email, "password": "Prueba#2026x"})
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    tanks = client.get("/api/tanks", headers=headers).json()
    tank_id = (tanks.get("items") if isinstance(tanks, dict) else tanks)[0]["id"]
    dev = _device(headers, tank_id)
    assert _send(dev["token"], {"temperature": 25}).status_code == 201

    export = client.get("/api/user/export", headers=headers).json()
    assert export["sensor_devices"][0]["name"] == "Sensor sala"
    assert "token" not in export["sensor_devices"][0] and "token_hash" not in export["sensor_devices"][0]
    assert export["sensor_readings"][0]["temperature"] == 25

    res = client.request("DELETE", "/api/user/account", headers=headers, json={"password": "Prueba#2026x"})
    assert res.status_code == 200, res.text
    db = SessionLocal()
    try:
        assert db.query(SensorDevice).filter(SensorDevice.id == dev["id"]).count() == 0
        assert db.query(SensorReading).filter(SensorReading.device_id == dev["id"]).count() == 0
    finally:
        db.close()
