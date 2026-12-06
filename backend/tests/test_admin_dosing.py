"""Calculadora de dosis según etiqueta: solo administrador y con los números de la etiqueta."""
import time

from fastapi.testclient import TestClient

from backend.main import app, auth_attempts
from backend.database import SessionLocal
from backend.models import User

client = TestClient(app)
URL = "/api/admin/dosing/calculate"


def _user(admin: bool):
    auth_attempts.clear()
    email = f"dosing_{'admin' if admin else 'user'}_{time.time_ns()}@example.test"
    res = client.post("/api/auth/register", json={"email": email, "password": "Prueba#2026x"})
    assert res.status_code == 201, res.text
    if admin:
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.email == email).one()
            u.is_admin = True
            db.commit()
        finally:
            db.close()
        res = client.post("/api/auth/login", json={"email": email, "password": "Prueba#2026x"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_only_admin_can_use_the_calculator():
    body = {"product": "aquaforest_kh_buffer", "volume_liters": 120, "current_value": 6.5, "target_value": 8}
    assert client.post(URL, json=body).status_code == 401
    assert client.post(URL, json=body, headers=_user(admin=False)).status_code == 403
    assert client.get("/api/admin/dosing/products", headers=_user(admin=False)).status_code == 403


def test_kh_example_120l_split_by_daily_max():
    res = client.post(URL, headers=_user(admin=True), json={
        "product": "aquaforest_kh_buffer", "volume_liters": 120, "current_value": 6.5, "target_value": 8})
    assert res.status_code == 200, res.text
    d = res.json()
    assert d["days"] == 3 and d["increase_per_day"] == 0.5
    assert d["dry_grams_per_day"] == 1.82      # 0.5 * 10 / 3.3 * 1.2
    assert d["solution_ml_per_day"] == 23       # 0.5 * 100 / 2.6 * 1.2
    assert "80 g" in d["solution_recipe"]


def test_calcium_and_magnesium_numbers():
    h = _user(admin=True)
    ca = client.post(URL, headers=h, json={"product": "aquaforest_calcium", "volume_liters": 120,
                                            "current_value": 400, "target_value": 420}).json()
    assert ca["days"] == 1 and ca["dry_grams_per_day"] == 6.67 and ca["solution_ml_per_day"] == 133
    mg = client.post(URL, headers=h, json={"product": "aquaforest_magnesium", "volume_liters": 120,
                                            "current_value": 1250, "target_value": 1350}).json()
    assert mg["days"] == 2 and mg["dry_grams_per_day"] == 50.0


def test_no_dose_when_already_at_target_and_validation():
    h = _user(admin=True)
    d = client.post(URL, headers=h, json={"product": "aquaforest_calcium", "volume_liters": 120,
                                           "current_value": 450, "target_value": 420}).json()
    assert d["days"] == 0 and d["dry_grams_per_day"] == 0 and d["warnings"]
    assert client.post(URL, headers=h, json={"product": "otro", "volume_liters": 120,
                                              "current_value": 1, "target_value": 2}).status_code in (400, 422)
    assert client.post(URL, headers=h, json={"product": "aquaforest_kh_buffer", "volume_liters": 120,
                                              "current_value": 7, "target_value": 40}).status_code in (400, 422)
