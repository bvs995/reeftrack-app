"""
AquaReef - Captcha (Cloudflare Turnstile).

Se activa solo si están definidas las dos variables:
  TURNSTILE_SITE_KEY    clave pública; la app la recibe del servidor cuando hace falta el captcha.
  TURNSTILE_SECRET_KEY  clave secreta; nunca sale del servidor.
Sin ellas el login no pide captcha y bloquea antes (ver backend/rate_limits.py).
"""
import logging
import os
from typing import Optional

import requests

logger = logging.getLogger("aquapulse.captcha")

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def site_key() -> str:
    return os.getenv("TURNSTILE_SITE_KEY", "").strip()


def _secret_key() -> str:
    return os.getenv("TURNSTILE_SECRET_KEY", "").strip()


def is_enabled() -> bool:
    return bool(site_key() and _secret_key())


def verify(token: Optional[str]) -> bool:
    """Valida el token con Cloudflare. Ante cualquier fallo responde False: nunca deja pasar por error."""
    if not token:
        return False
    try:
        resp = requests.post(VERIFY_URL, data={"secret": _secret_key(), "response": token}, timeout=5)
        result = resp.json()
    except (requests.RequestException, ValueError) as exc:
        logger.error("No se pudo validar el captcha con Cloudflare: %s", type(exc).__name__)
        return False
    if result.get("success") is True:
        return True
    logger.warning("Captcha rechazado por Cloudflare: %s", result.get("error-codes"))
    return False
