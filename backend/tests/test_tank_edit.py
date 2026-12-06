"""
Editar un acuario desde el modal "Editar Acuario": el frontend manda el mismo payload que al
crear (incluye el alias `type`), y cambiar de biotipo debe dejar perfil y equipo coherentes.
"""
import time

from fastapi.testclient import TestClient

from backend.main import app, auth_attempts
from backend.database import SessionLocal
from backend.models import Tank

client = TestClient(app)


def _user_and_tank():
    auth_attempts.clear()
    email = f"tankedit_{time.time_ns()}@example.test"
    res = client.post("/api/auth/register", json={"email": email, "password": "Prueba#2026x", "full_name": "Edit"})
    assert res.status_code == 201, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    tanks = client.get("/api/tanks", headers=headers).json()
    tank_id = (tanks.get("items") if isinstance(tanks, dict) else tanks)[0]["id"]
    return headers, tank_id


def _modal_payload(tank_type, volume, notes="Acuario inicial creado automáticamente"):
    """Réplica del payload de TankManagementModal.handleSubmit."""
    marine = tank_type in ("fish_only", "mixed_reef", "lps_reef", "sps_reef")
    coral = tank_type in ("mixed_reef", "lps_reef", "sps_reef")
    return {
        "name": "Mi Acuario Principal",
        "tank_type": tank_type,
        "type": tank_type,
        "volume_liters": volume,
        "reef_profile": tank_type if marine else None,
        "dosing_method": "water_changes" if coral else None,
        "lighting_par": 250 if coral else None,
        "flow_profile": "moderate_indirect" if coral else None,
        "notes": notes,
    }


def test_edit_from_modal_with_type_alias_succeeds():
    headers, tank_id = _user_and_tank()
    res = client.put(f"/api/tanks/{tank_id}", json=_modal_payload("fish_only", 120), headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["tank_type"] == "fish_only" and body["volume_liters"] == 120


def test_switching_to_freshwater_clears_marine_profile_and_coral_equipment():
    headers, tank_id = _user_and_tank()
    assert client.put(f"/api/tanks/{tank_id}", json=_modal_payload("sps_reef", 300), headers=headers).status_code == 200

    res = client.put(f"/api/tanks/{tank_id}", json=_modal_payload("planted", 90), headers=headers)
    assert res.status_code == 200, res.text

    db = SessionLocal()
    try:
        tank = db.query(Tank).filter(Tank.id == tank_id).one()
        assert tank.tank_type == "planted"
        assert tank.volume_liters == 90
        assert tank.reef_profile is None
        assert tank.dosing_method is None and tank.lighting_par is None and tank.flow_profile is None
    finally:
        db.close()


def test_partial_update_keeps_other_fields():
    headers, tank_id = _user_and_tank()
    client.put(f"/api/tanks/{tank_id}", json=_modal_payload("lps_reef", 200), headers=headers)
    res = client.put(f"/api/aquariums/{tank_id}", json={"volume_liters": 210}, headers=headers)
    assert res.status_code == 200, res.text
    db = SessionLocal()
    try:
        tank = db.query(Tank).filter(Tank.id == tank_id).one()
        assert tank.volume_liters == 210
        assert tank.tank_type == "lps_reef" and tank.reef_profile == "lps_reef"
        assert tank.dosing_method == "water_changes"
    finally:
        db.close()


def test_unknown_fields_and_invalid_types_still_rejected():
    headers, tank_id = _user_and_tank()
    assert client.put(f"/api/tanks/{tank_id}", json={"is_admin": True}, headers=headers).status_code in (400, 422)
    assert client.put(f"/api/tanks/{tank_id}", json={"type": "alien_water"}, headers=headers).status_code in (400, 422)
