"""Corregir y eliminar un cambio de agua desde el historial."""
import time

from fastapi.testclient import TestClient

from backend.main import app, auth_attempts

client = TestClient(app)


def _user_and_tank():
    auth_attempts.clear()
    email = f"wcedit_{time.time_ns()}@example.test"
    res = client.post("/api/auth/register", json={"email": email, "password": "Prueba#2026x"})
    assert res.status_code == 201, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    tanks = client.get("/api/tanks", headers=headers).json()
    tank_id = (tanks.get("items") if isinstance(tanks, dict) else tanks)[0]["id"]
    return headers, tank_id


def _create(headers, tank_id):
    res = client.post(f"/api/tanks/{tank_id}/water-changes", headers=headers, json={
        "volume_liters": 24, "percentage": 20, "performed_at": "2026-12-07T00:10:00Z",
        "notes": "Sal Reef Crystal"})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_edit_updates_only_sent_fields():
    h, tank = _user_and_tank()
    wc = _create(h, tank)
    res = client.patch(f"/api/tanks/{tank}/water-changes/{wc}", headers=h, json={
        "volume_liters": 30, "percentage": 25, "performed_at": "2026-12-06T22:47:00Z"})
    assert res.status_code == 200, res.text
    d = res.json()
    assert d["volume_liters"] == 30 and d["percentage"] == 25
    assert d["performed_at"].startswith("2026-12-06T22:47")
    assert d["notes"] == "Sal Reef Crystal"
    listed = client.get(f"/api/tanks/{tank}/water-changes", headers=h).json()
    assert listed[0]["volume_liters"] == 30


def test_clear_notes_and_validation():
    h, tank = _user_and_tank()
    wc = _create(h, tank)
    url = f"/api/tanks/{tank}/water-changes/{wc}"
    assert client.patch(url, headers=h, json={"notes": ""}).json()["notes"] is None
    assert client.patch(url, headers=h, json={"volume_liters": 0}).status_code in (400, 422)
    assert client.patch(url, headers=h, json={"volume_liters": None}).status_code in (400, 422)
    assert client.patch(url, headers=h, json={"percentage": 150}).status_code in (400, 422)
    assert client.patch(url, headers=h, json={"tank_id": 99}).status_code in (400, 422)


def test_other_user_cannot_edit_or_delete():
    h_a, tank_a = _user_and_tank()
    wc = _create(h_a, tank_a)
    h_b, tank_b = _user_and_tank()
    url = f"/api/tanks/{tank_a}/water-changes/{wc}"
    assert client.patch(url, headers=h_b, json={"volume_liters": 1}).status_code == 404
    assert client.delete(url, headers=h_b).status_code == 404
    # Tampoco usando su propio tanque en la URL
    assert client.patch(f"/api/tanks/{tank_b}/water-changes/{wc}", headers=h_b, json={"volume_liters": 1}).status_code == 404
    assert client.patch(url, json={"volume_liters": 1}).status_code == 401


def test_delete_removes_record():
    h, tank = _user_and_tank()
    wc = _create(h, tank)
    assert client.delete(f"/api/tanks/{tank}/water-changes/{wc}", headers=h).status_code == 204
    assert client.get(f"/api/tanks/{tank}/water-changes", headers=h).json() == []
    assert client.delete(f"/api/tanks/{tank}/water-changes/{wc}", headers=h).status_code == 404
