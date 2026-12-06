"""
El panel debe mostrar el último valor registrado de CADA parámetro, aunque se haya medido en
registros distintos, y un 0 (amoníaco/nitrito en 0) es un valor válido, no "sin dato".
"""
import time

from fastapi.testclient import TestClient

from backend.main import app, auth_attempts

client = TestClient(app)


def _setup():
    auth_attempts.clear()
    res = client.post("/api/auth/register", json={"email": f"dash_{time.time_ns()}@example.test", "password": "Prueba#2026x"})
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    tanks = client.get("/api/tanks", headers=headers).json()
    tank_id = (tanks.get("items") if isinstance(tanks, dict) else tanks)[0]["id"]
    # Marino de solo peces, como el acuario del usuario
    assert client.put(f"/api/tanks/{tank_id}", headers=headers,
                      json={"tank_type": "fish_only", "volume_liters": 120}).status_code == 200
    return headers, tank_id


def _values(headers, tank_id):
    data = client.get(f"/api/tanks/{tank_id}/analytics", headers=headers).json()
    params = data.get("parameters") or data.get("params") or []
    return {p["parameter_code"]: p["latest_value"] for p in params}


def test_each_parameter_shows_its_latest_value_across_separate_measurements():
    headers, tank_id = _setup()
    readings = [
        {"salinity": 1.026, "temperature": 22.3, "timestamp": "2026-12-07T00:54:00"},
        {"phosphate": 1.0, "timestamp": "2026-12-07T01:08:00"},
        {"ph": 8.0, "timestamp": "2026-12-07T01:15:00"},
        {"ammonia": 0.0, "nitrite": 0.0, "timestamp": "2026-12-07T01:26:00"},
        {"nitrate": 160, "timestamp": "2026-12-07T01:52:00"},
    ]
    for r in readings:
        res = client.post(f"/api/tanks/{tank_id}/measurements", headers=headers, json=r)
        assert res.status_code in (200, 201), res.text

    v = _values(headers, tank_id)
    assert v.get("salinity") == 1.026
    assert v.get("ph") == 8.0
    assert v.get("po4") == 1.0
    assert v.get("no3") == 160
    assert v.get("ammonia") == 0.0, "amoníaco 0 es un valor válido"
    assert v.get("nitrite") == 0.0, "nitrito 0 es un valor válido"


def test_newer_reading_wins():
    headers, tank_id = _setup()
    for r in ({"ph": 7.9, "timestamp": "2026-12-01T10:00:00"}, {"ph": 8.2, "timestamp": "2026-12-02T10:00:00"},
              {"nitrate": 20, "timestamp": "2026-12-03T10:00:00"}):
        client.post(f"/api/tanks/{tank_id}/measurements", headers=headers, json=r)
    assert _values(headers, tank_id).get("ph") == 8.2
