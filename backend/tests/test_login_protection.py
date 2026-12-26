"""
Protección del inicio de sesión: límite de intentos, captcha (Cloudflare Turnstile) y bloqueo temporal.

Solo se simula la llamada HTTP a Cloudflare; todo lo demás (BD, endpoint, contadores) es real.
"""
import time
import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend import captcha, rate_limits
from backend.auth import hash_password
from backend.database import SessionLocal
from backend.main import app
from backend.models import RateLimitRecord, User

GOOD = "Correcta123!"
BAD = "Incorrecta123!"


@pytest.fixture(autouse=True)
def clean_limits(monkeypatch):
    monkeypatch.setattr(rate_limits, "AUTH_RATE_LIMIT_IP_MAX", 1000)
    monkeypatch.delenv("TURNSTILE_SITE_KEY", raising=False)
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    _wipe()
    yield
    _wipe()


def _wipe():
    db = SessionLocal()
    db.query(RateLimitRecord).delete()
    db.commit()
    db.close()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def email():
    addr = f"login_{uuid.uuid4().hex[:10]}@reef.com"
    db = SessionLocal()
    db.add(User(email=addr, hashed_password=hash_password(GOOD), is_active=True, email_verified=True))
    db.commit()
    db.close()
    yield addr
    db = SessionLocal()
    db.query(User).filter(User.email == addr).delete()
    db.commit()
    db.close()


@pytest.fixture
def turnstile(monkeypatch):
    """Captcha configurado; Cloudflare solo acepta el token 'ok'."""
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "site-key-publica")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secreto-de-prueba")

    def fake_post(url, data=None, timeout=None, **kw):
        assert data["secret"] == "secreto-de-prueba"
        resp = MagicMock()
        resp.json.return_value = {"success": data["response"] == "ok"}
        return resp

    with patch.object(captcha.requests, "post", side_effect=fake_post) as m:
        yield m


def attempt(client, email, password=BAD, token=None):
    body = {"email": email, "password": password}
    if token is not None:
        body["captcha_token"] = token
    return client.post("/api/auth/login", json=body)


# ------------------------------------------------------------------ captcha

def test_quinto_fallo_avisa_que_el_siguiente_necesita_captcha(client, email, turnstile):
    for _ in range(4):
        r = attempt(client, email)
        assert r.status_code == 401
        assert "captcha_required" not in r.json()
    r = attempt(client, email)
    assert r.status_code == 401
    assert r.json()["captcha_required"] is True
    assert r.json()["captcha_site_key"] == "site-key-publica"
    assert "secreto-de-prueba" not in r.text


def test_sin_captcha_no_se_entra_ni_con_la_contrasena_correcta(client, email, turnstile):
    for _ in range(5):
        attempt(client, email)
    r = attempt(client, email, GOOD)
    assert r.status_code == 403
    assert r.json()["captcha_required"] is True
    assert isinstance(r.json()["detail"], str)
    assert attempt(client, email, GOOD, token="falso").status_code == 403


def test_con_captcha_valido_y_contrasena_correcta_entra_y_reinicia_el_contador(client, email, turnstile):
    for _ in range(5):
        attempt(client, email)
    assert attempt(client, email, GOOD, token="ok").status_code == 200
    r = attempt(client, email)
    assert r.status_code == 401
    assert "captcha_required" not in r.json()


def test_enviar_sin_captcha_no_acerca_al_bloqueo(client, email, turnstile):
    for _ in range(5):
        attempt(client, email)
    for _ in range(10):
        assert attempt(client, email, GOOD).status_code == 403
    assert attempt(client, email, GOOD, token="ok").status_code == 200


def test_si_cloudflare_no_responde_no_se_deja_pasar(client, email, turnstile):
    for _ in range(5):
        attempt(client, email)
    turnstile.side_effect = captcha.requests.RequestException("sin red")
    assert attempt(client, email, GOOD, token="ok").status_code == 403


def test_muchos_fallos_desde_una_ip_piden_captcha_en_vez_de_bloquear_a_todos(client, email, turnstile, monkeypatch):
    monkeypatch.setattr(rate_limits, "AUTH_RATE_LIMIT_IP_MAX", 3)
    for i in range(3):
        attempt(client, f"otra{i}@reef.com")
    r = attempt(client, email, GOOD)
    assert r.status_code == 403
    assert r.json()["captcha_required"] is True
    assert attempt(client, email, GOOD, token="ok").status_code == 200


# ------------------------------------------------------------------ bloqueo temporal

def lock_account(client, email):
    for _ in range(5):
        attempt(client, email)
    for _ in range(5):
        last = attempt(client, email, token="ok")
    return last


def test_diez_fallos_bloquean_la_cuenta_quince_minutos(client, email, turnstile):
    last = lock_account(client, email)
    assert last.status_code == 401
    assert last.json()["locked"] is True
    r = attempt(client, email, GOOD, token="ok")
    assert r.status_code == 429
    assert r.json()["locked"] is True
    assert 890 <= r.json()["retry_after"] <= 900
    assert 890 <= int(r.headers["Retry-After"]) <= 900


def test_el_bloqueo_vence_solo_y_despues_sigue_pidiendo_captcha(client, email, turnstile):
    lock_account(client, email)
    real = time.time()
    with patch.object(rate_limits, "_now_ts", return_value=real + 901):
        assert attempt(client, email, GOOD).status_code == 403
        assert attempt(client, email, GOOD, token="ok").status_code == 200


def test_bloquear_una_cuenta_no_afecta_a_otras(client, email, turnstile):
    lock_account(client, "victima@reef.com")
    assert attempt(client, email, GOOD).status_code == 200


def test_el_bloqueo_no_revela_si_el_correo_existe(client, email, turnstile):
    existente = lock_account(client, email).json()
    inexistente = lock_account(client, "nadie-con-este-correo@reef.com").json()
    assert existente["detail"] == inexistente["detail"]
    assert existente.keys() == inexistente.keys()


def test_sin_captcha_configurado_se_bloquea_tras_cinco_fallos(client, email):
    for _ in range(5):
        assert attempt(client, email).status_code == 401
    r = attempt(client, email, GOOD)
    assert r.status_code == 429
    assert r.json()["locked"] is True


def test_iniciar_sesion_bien_no_gasta_intentos(client, email):
    for _ in range(12):
        assert attempt(client, email, GOOD).status_code == 200


# ------------------------------------------------------------------ registro y recuperación

def test_registro_pide_captcha_si_la_ip_supera_el_limite(client, turnstile, monkeypatch):
    monkeypatch.setattr(rate_limits, "AUTH_RATE_LIMIT_IP_MAX", 2)
    for i in range(2):
        client.post("/api/auth/forgot-password", json={"email": f"x{i}@reef.com"})
    r = client.post("/api/auth/forgot-password", json={"email": "x9@reef.com"})
    assert r.status_code == 403 and r.json()["captcha_required"] is True
    r = client.post("/api/auth/forgot-password", json={"email": "x9@reef.com", "captcha_token": "ok"})
    assert r.status_code == 200
    r = client.post("/api/auth/register", json={"email": f"n{uuid.uuid4().hex[:8]}@reef.com", "password": GOOD})
    assert r.status_code == 403 and r.json()["captcha_required"] is True
