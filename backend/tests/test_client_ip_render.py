"""
IP real del cliente en Render, con las cadenas que se ven en producción.

Todo el tráfico público de Render entra por Cloudflare, que escribe CF-Connecting-IP con la IP que se
conectó y rechaza (403) las peticiones que ya la traen. Render añade además una IP interna (10.x) al
final de X-Forwarded-For; por eso contar un solo salto devolvía una IP interna compartida por todos.
"""
import os
from unittest.mock import MagicMock, patch

import pytest

from backend.rate_limits import client_ip_key, get_client_ip

PEER = "10.28.123.213"
RENDER_HOP = "10.29.4.8"
VERCEL_EGRESS = "76.76.21.21"
ALICE = "198.51.100.10"
BOB = "198.51.100.20"
ATTACKER = "203.0.113.66"
SECRET = "secreto-de-prueba"


def make_request(xff=None, cf=None, secret=None, peer=PEER):
    req = MagicMock()
    req.client.host = peer
    headers = {"X-Forwarded-For": xff, "CF-Connecting-IP": cf, "X-Proxy-Secret": secret}
    req.headers = {k: v for k, v in headers.items() if v is not None}
    return req


@pytest.fixture
def render():
    env = {"RENDER": "true", "TRUSTED_PROXY_HOPS": "1", "PROXY_SHARED_SECRET": SECRET}
    with patch.dict(os.environ, env):
        yield


def via_vercel(visitor, secret=SECRET):
    return make_request(xff=f"{visitor}, {VERCEL_EGRESS}, {RENDER_HOP}", cf=VERCEL_EGRESS, secret=secret)


def test_directo_a_render_devuelve_la_ip_publica(render):
    assert get_client_ip(make_request(xff=f"{ALICE}, {RENDER_HOP}", cf=ALICE)) == ALICE


def test_por_vercel_cada_visitante_tiene_su_ip(render):
    assert get_client_ip(via_vercel(ALICE)) == ALICE
    assert get_client_ip(via_vercel(BOB)) == BOB


def test_directo_no_puede_falsificar_x_forwarded_for(render):
    req = make_request(xff=f"{ALICE}, {VERCEL_EGRESS}, {ATTACKER}, {RENDER_HOP}", cf=ATTACKER)
    assert get_client_ip(req) == ATTACKER


def test_directo_con_secreto_inventado_se_queda_con_su_ip(render):
    req = make_request(xff=f"{ALICE}, {ATTACKER}, {RENDER_HOP}", cf=ATTACKER, secret="$ORIGIN_SECRET")
    assert get_client_ip(req) == ATTACKER


def test_por_vercel_sin_secreto_agrupa_por_la_salida_de_vercel(render):
    assert get_client_ip(via_vercel(ALICE, secret=None)) == VERCEL_EGRESS


def test_por_vercel_una_ip_inventada_a_la_izquierda_no_cuenta(render):
    req = make_request(xff=f"6.6.6.6, {ALICE}, {VERCEL_EGRESS}, {RENDER_HOP}", cf=VERCEL_EGRESS, secret=SECRET)
    assert get_client_ip(req) == ALICE


def test_por_vercel_repetir_la_ip_de_salida_no_engana(render):
    """Se usa la última aparición de la IP de Vercel, que es la que añadió Cloudflare."""
    req = make_request(
        xff=f"6.6.6.6, {VERCEL_EGRESS}, {ALICE}, {VERCEL_EGRESS}, {RENDER_HOP}", cf=VERCEL_EGRESS, secret=SECRET
    )
    assert get_client_ip(req) == ALICE


@pytest.mark.parametrize("xff", [None, f"{VERCEL_EGRESS}, {RENDER_HOP}", f"basura, {VERCEL_EGRESS}, {RENDER_HOP}"])
def test_por_vercel_sin_visitante_legible_usa_la_salida(render, xff):
    assert get_client_ip(make_request(xff=xff, cf=VERCEL_EGRESS, secret=SECRET)) == VERCEL_EGRESS


def test_fuera_de_render_se_ignora_cf_connecting_ip():
    with patch.dict(os.environ, {"RENDER": "", "TRUSTED_PROXY_HOPS": "0"}):
        assert get_client_ip(make_request(cf=ALICE, peer=ATTACKER)) == ATTACKER


def test_un_par_publico_no_puede_usar_cf_connecting_ip(render):
    """Si alguien llegara al contenedor sin pasar por el balanceador, su cabecera no vale."""
    with patch.dict(os.environ, {"TRUSTED_PROXY_HOPS": "0"}):
        assert get_client_ip(make_request(cf=ALICE, peer=ATTACKER)) == ATTACKER


def test_ipv6_se_agrupa_por_red_64(render):
    """Una conexión doméstica tiene 2^64 direcciones IPv6: rotarlas no debe reiniciar el contador."""
    a = client_ip_key(make_request(cf="2001:db8:1:2::1"))
    b = client_ip_key(make_request(cf="2001:db8:1:2:ffff::9"))
    otra = client_ip_key(make_request(cf="2001:db8:1:3::1"))
    assert a == b != otra


def test_ipv4_se_cuenta_entera(render):
    assert client_ip_key(make_request(cf=ALICE)) == ALICE


def test_login_un_visitante_no_frena_a_otro(render):
    from fastapi import HTTPException
    from backend.rate_limits import auth_attempts, check_auth_rate_limit

    auth_attempts.clear()
    try:
        for _ in range(5):
            check_auth_rate_limit(via_vercel(ALICE))
        with pytest.raises(HTTPException):
            check_auth_rate_limit(via_vercel(ALICE))
        check_auth_rate_limit(via_vercel(BOB))
    finally:
        auth_attempts.clear()
