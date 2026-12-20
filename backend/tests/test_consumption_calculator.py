"""
Calculadora de consumo diario: tramos por cambios de agua, aporte de la dosis y dosis de mantenimiento.
"""
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.consumption import ConsumptionRequest, DoseIn, compute_consumption, dose_rise_per_day, pooled_slope
from backend.main import app, auth_attempts

client = TestClient(app)
NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
TARGETS = {"kh": {"min": 8, "max": 9, "ok_min": 7, "ok_max": 11},
           "calcium": {"min": 400, "max": 440, "ok_min": 380, "ok_max": 480},
           "magnesium": {"min": 1300, "max": 1350}}


def _m(days_ago, **kw):
    return SimpleNamespace(timestamp=NOW - timedelta(days=days_ago), **kw)


def _row(res, key):
    return next(p for p in res["parameters"] if p["parameter"] == key)


def test_pooled_slope_ignores_jump_from_water_change():
    # Baja 0.2 dKH/día; el cambio de agua del día 10 la sube 1 dKH de golpe
    pts = [(NOW - timedelta(days=d), 8.0 - 0.2 * (14 - d) + (1.0 if d < 10 else 0)) for d in (14, 12, 11, 8, 6, 4)]
    fit = pooled_slope(pts, [NOW - timedelta(days=10)])
    assert abs(fit["slope"] + 0.2) < 1e-6 and fit["segments"] == 2
    naive = pooled_slope(pts, [])
    assert naive["slope"] > -0.2, "sin cortar en el cambio de agua el consumo parecería menor"


def test_not_enough_data():
    res = compute_consumption([_m(2, kh=8.0), _m(1, kh=7.9)], [], 100, TARGETS, ConsumptionRequest(), NOW)
    assert _row(res, "kh")["status"] == "sin_datos"


def test_consumption_adds_dose_and_gives_maintenance_dose():
    # 200 L, KH estable en 8.0 dosificando 100 ml/día de KH Buffer en solución (sube 2.6 dKH por 100 ml en 100 L)
    ms = [_m(d, kh=8.0 + (0.02 if d % 2 else -0.02)) for d in range(1, 15)]
    req = ConsumptionRequest(doses={"kh": DoseIn(amount=100, unit="solution_ml")})
    row = _row(compute_consumption(ms, [], 200, TARGETS, req, NOW), "kh")
    assert abs(row["dose_per_day"] - 1.3) < 1e-6        # 2.6 × 100/200
    assert row["status"] == "consume" and abs(row["consumption_per_day"] - 1.3) < 0.05
    plan = row["dose_plan"]
    assert plan["unit"] == "ml" and plan["keep"] is True and plan["current_amount"] == 100


def test_rising_more_than_dose_is_flagged():
    ms = [_m(d, calcium=400 + 3 * (14 - d)) for d in range(0, 15, 2)]
    row = _row(compute_consumption(ms, [], 100, TARGETS, ConsumptionRequest(), NOW), "calcium")
    assert row["status"] == "sube"
    assert row["days_to_limit"] > 0 and row["limit"] == 480


def test_days_to_limit_and_ratio_warning():
    ms = [_m(d, kh=8.5 - 0.1 * (14 - d), calcium=430 - 3.0 * (14 - d)) for d in range(0, 15, 2)]
    res = compute_consumption(ms, [], 100, TARGETS, ConsumptionRequest(), NOW)
    kh = _row(res, "kh")
    assert kh["status"] == "consume" and kh["days_to_limit"] == int((kh["latest"] - 7) / 0.1)
    assert res["ratio_note"] and "30.0" in res["ratio_note"]   # 3 ppm/día ÷ 0.1 dKH/día


def test_wrong_product_for_parameter_is_ignored():
    assert dose_rise_per_day("kh", DoseIn(amount=50, product="aquaforest_calcium"), 100) is None
    assert dose_rise_per_day("kh", DoseIn(amount=2, unit="custom_ml", rise_per_ml_100l=0.5), 50) == 2.0


def _user():
    auth_attempts.clear()
    res = client.post("/api/auth/register",
                      json={"email": f"consumo_{time.time_ns()}@example.test", "password": "Prueba#2026x"})
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    tanks = client.get("/api/tanks", headers=headers).json()
    return headers, (tanks.get("items") if isinstance(tanks, dict) else tanks)[0]["id"]


def _accept(headers):
    consent = client.get("/api/dosing/consent", headers=headers).json()
    assert consent["accepted"] is False and len(consent["points"]) >= 5
    res = client.post("/api/dosing/consent", headers=headers, json={"version": consent["version"]})
    assert res.status_code == 201
    return consent["version"]


def test_endpoint_reef_only_and_ownership():
    headers, tank_id = _user()
    assert client.post(f"/api/tanks/{tank_id}/consumption", headers=headers, json={}).status_code == 403, \
        "sin aceptar el aviso no se calcula"
    _accept(headers)
    res = client.post(f"/api/tanks/{tank_id}/consumption", headers=headers, json={"window_days": 21})
    assert res.status_code == 200, res.text
    assert {p["parameter"] for p in res.json()["parameters"]} == {"kh", "calcium", "magnesium"}

    other, _ = _user()
    _accept(other)
    assert client.post(f"/api/tanks/{tank_id}/consumption", headers=other, json={}).status_code == 404

    client.put(f"/api/tanks/{tank_id}", headers=headers, json={"reef_profile": "fish_only"})
    client.patch(f"/api/tanks/{tank_id}", headers=headers, json={"reef_profile": "fish_only"})
    res = client.post(f"/api/tanks/{tank_id}/consumption", headers=headers, json={})
    assert res.status_code == 409
    assert client.get("/api/dosing/products", headers=headers).status_code == 200


# ------------------------------------------------------------------ protecciones

def _declining(kh_rate=0.1, ca_rate=0.7, days=range(0, 21, 2), **extra):
    return [_m(d, kh=8.5 - kh_rate * (20 - d), calcium=440 - ca_rate * (20 - d), **extra) for d in days]


def test_first_step_never_jumps_to_the_full_dose():
    # Sin dosis hoy y consumo de 0.1 dKH/día en 100 L con KH Buffer en solución
    row = _row(compute_consumption(_declining(), [], 100, TARGETS, ConsumptionRequest(), NOW), "kh")
    plan = row["dose_plan"]
    assert plan["keep"] is False and plan["direction"] == "subir"
    assert 0 < plan["start_amount"] < plan["target_amount"]
    assert plan["start_amount"] <= round(plan["target_amount"] * 0.75 + 0.1, 1)


def test_step_is_capped_by_label_max_daily():
    # Consumo de 1.5 dKH/día sin dosis: el primer paso no puede subir más de 0.25 dKH/día (mitad de 0.5)
    ms = [_m(d, kh=12 - 1.5 * (20 - d), calcium=480 - 10.7 * (20 - d)) for d in range(14, 21)]
    row = _row(compute_consumption(ms, [], 100, TARGETS, ConsumptionRequest(), NOW), "kh")
    plan = row["dose_plan"]
    assert plan is not None and plan["steps"] >= 6
    start_rise = plan["start_amount"] / 100 * 2.6   # ml de solución en 100 L -> dKH
    assert start_rise <= 0.25 + 0.01
    assert plan["target_amount"] > plan["start_amount"] * 5


def test_typos_are_discarded_and_reported():
    ms = _declining() + [_m(1, kh=80.0)]
    row = _row(compute_consumption(ms, [], 100, TARGETS, ConsumptionRequest(), NOW), "kh")
    assert any("descartaron 1" in w for w in row["warnings"])
    assert row["consumption_per_day"] < 0.2


def test_implausible_consumption_gives_no_dose():
    ms = [_m(d, kh=12 - 0.4 * (20 - d)) for d in range(10, 21, 2)]  # baja 0.4/día...
    req = ConsumptionRequest(doses={"kh": DoseIn(amount=500, unit="solution_ml")})  # ...dosificando 13 dKH/día
    row = _row(compute_consumption(ms, [], 100, TARGETS, req, NOW), "kh")
    assert row["status"] == "revisar" and row["dose_plan"] is None
    assert any("más de lo que consume" in b for b in row["dose_blocked"])


def test_kalkwasser_blocks_kh_and_calcium_doses_but_not_magnesium():
    ms = [_m(d, kh=8.5 - 0.1 * (20 - d), calcium=440 - 0.7 * (20 - d), magnesium=1350 - 1.0 * (20 - d))
          for d in range(0, 21, 2)]
    res = compute_consumption(ms, [], 100, TARGETS, ConsumptionRequest(), NOW, dosing_method="kalkwasser")
    assert _row(res, "kh")["dose_plan"] is None and _row(res, "calcium")["dose_plan"] is None
    assert _row(res, "magnesium")["dose_plan"] is not None


def test_low_confidence_gives_no_dose():
    noisy = [_m(d, kh=8.0 + (0.6 if d % 4 else -0.6) - 0.02 * (20 - d)) for d in range(0, 21, 2)]
    row = _row(compute_consumption(noisy, [], 100, TARGETS, ConsumptionRequest(), NOW), "kh")
    assert row["dose_plan"] is None


def test_kh_calcium_mismatch_blocks_both():
    res = compute_consumption(_declining(kh_rate=0.1, ca_rate=3.0), [], 100, TARGETS, ConsumptionRequest(), NOW)
    assert res["ratio_note"]
    assert _row(res, "kh")["dose_plan"] is None and _row(res, "calcium")["dose_plan"] is None


def test_consent_is_recorded_once_and_old_version_rejected():
    headers, _ = _user()
    assert client.post("/api/dosing/consent", headers=headers, json={"version": "0.9"}).status_code == 409
    v = _accept(headers)
    again = client.post("/api/dosing/consent", headers=headers, json={"version": v})
    assert again.status_code == 201
    assert client.get("/api/dosing/consent", headers=headers).json()["accepted"] is True
    export = client.get("/api/user/export", headers=headers)
    if export.status_code == 200:
        consents = export.json()["consents"]
        assert len(consents) == 1 and consents[0]["version"] == v and len(consents[0]["text_sha256"]) == 64
