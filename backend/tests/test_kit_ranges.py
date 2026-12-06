"""
Las lecturas máximas de las tablas de color de los kits más comunes (API: nitrato 160 ppm,
fosfato 10 ppm, amoníaco 8 ppm) deben poder registrarse: son justo las lecturas que importan.
"""
import re
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app, auth_attempts

client = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent.parent


def _form_maxes(key):
    src = (ROOT / "frontend" / "src" / "components" / "QuickEntryForm.jsx").read_text(encoding="utf-8")
    lines = src.split("\n")
    out = []
    for i, line in enumerate(lines):
        if f"key: '{key}'" in line:
            for j in range(i, min(i + 9, len(lines))):
                m = re.search(r"max: '([^']*)'", lines[j])
                if m:
                    out.append(float(m.group(1)))
                    break
    return out


def test_entry_form_accepts_kit_maximums():
    for key, kit_max in (("nitrate", 160), ("phosphate", 10), ("ammonia", 8)):
        maxes = _form_maxes(key)
        assert maxes, f"no se encontró el campo {key}"
        assert all(m >= kit_max for m in maxes), f"{key}: el formulario limita a {maxes}, el kit llega a {kit_max}"


def test_backend_stores_high_nitrate_reading():
    auth_attempts.clear()
    res = client.post("/api/auth/register", json={"email": f"kit_{time.time_ns()}@example.test", "password": "Prueba#2026x"})
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    tanks = client.get("/api/tanks", headers=headers).json()
    tank_id = (tanks.get("items") if isinstance(tanks, dict) else tanks)[0]["id"]
    ok = client.post(f"/api/tanks/{tank_id}/measurements", headers=headers,
                     json={"nitrate": 160, "phosphate": 10, "ammonia": 8})
    assert ok.status_code in (200, 201), ok.text
    assert client.post(f"/api/tanks/{tank_id}/measurements", headers=headers,
                       json={"nitrate": 500}).status_code in (400, 422)
