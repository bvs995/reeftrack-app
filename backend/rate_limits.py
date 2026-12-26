"""
AquaReef - Módulo Centralizado de Rate Limiting y Cuotas Persistentes (P1.7 / P2.17)
"""
import hmac
import ipaddress
import os
import threading
import time
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any

from fastapi import Request, HTTPException, status
from backend import captcha
from backend.database import SessionLocal
from backend.models import UserDailyQuota, RateLimitRecord
from backend.services.email_service import mask_email

logger = logging.getLogger("aquapulse.rate_limits")

# ------------------------------------------------------------------------------
# Resolución de la IP real del cliente (P1.7)
#
# Cadena en producción:  navegador -> Vercel (/api/*) -> Cloudflare de Render -> Render -> uvicorn
#
# En Render manda CF-Connecting-IP: todo su tráfico público entra por Cloudflare, que la escribe con
# la IP que se conectó y rechaza (403) las peticiones que ya la traen, así que no se puede falsificar.
# Si quien se conectó fue Vercel (lo prueba el secreto), el visitante es la entrada de
# X-Forwarded-For que está justo a la izquierda de la IP de Vercel. Ver _render_client_ip.
#
# Fuera de Render se cuentan saltos en X-Forwarded-For.
# Cada proxy AÑADE a la derecha de X-Forwarded-For la IP que se conectó con él; lo que esté a la
# izquierda lo escribió quien hizo la petición y puede ser falso. Por eso nunca se toma la primera
# entrada: se cuentan desde la derecha los saltos que sí son de confianza.
#
#   TRUSTED_PROXY_HOPS   Proxies delante de la app que no se pueden saltar. En Render solo se usa si
#                        faltara CF-Connecting-IP.
#   PROXY_SHARED_SECRET  Secreto que Vercel pone en la cabecera X-Proxy-Secret (transform "set"
#                        de vercel.json, que pisa cualquier valor que mande el visitante). Si la
#                        petición lo trae, se confía en un salto más: el de Vercel. Admite varios
#                        valores separados por comas para rotarlo sin cortes.
#   FORWARDED_ALLOW_IPS  IPs/CIDR de proxies identificables por su IP (por defecto loopback, para
#                        desarrollo con proxy local). OJO: uvicorn también lee esta variable y, si
#                        el par es de confianza, reescribe request.client.host antes de que llegue
#                        aquí; con "*" toma la primera entrada (falsificable). No definirla en Render.
# ------------------------------------------------------------------------------
PROXY_SECRET_HEADER = "X-Proxy-Secret"
INTERNAL_NETWORKS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def _parse_ip(value: str) -> Optional[ipaddress._BaseAddress]:
    """Interpreta una entrada de X-Forwarded-For ("1.2.3.4", "1.2.3.4:5678", "[::1]:80")."""
    value = (value or "").strip().strip('"')
    if not value:
        return None
    if value.startswith("["):  # IPv6 con puerto
        value = value[1:].split("]", 1)[0]
    elif value.count(":") == 1:  # IPv4 con puerto
        value = value.split(":", 1)[0]
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def _trusted_networks() -> tuple[bool, list]:
    raw = os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1,::1")
    trust_all = False
    networks = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        if item == "*":
            trust_all = True
            continue
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            logger.warning("FORWARDED_ALLOW_IPS contiene un valor inválido e ignorado: %r", item)
    return trust_all, networks


def _trusted_proxy_hops() -> int:
    try:
        return max(0, int(os.getenv("TRUSTED_PROXY_HOPS", "0")))
    except ValueError:
        logger.warning("TRUSTED_PROXY_HOPS no es un entero; se usa 0.")
        return 0


def _has_valid_proxy_secret(request: Request) -> bool:
    raw = os.getenv("PROXY_SHARED_SECRET", "")
    secrets_ = [s.strip() for s in raw.split(",") if s.strip()]
    if not secrets_:
        return False
    provided = request.headers.get(PROXY_SECRET_HEADER) or ""
    if not provided:
        return False
    provided_b = provided.encode("utf-8")
    # Comparar contra todos sin cortocircuito para no filtrar cuál coincide por tiempo.
    match = False
    for candidate in secrets_:
        match |= hmac.compare_digest(provided_b, candidate.encode("utf-8"))
    return match


def _render_client_ip(request: Request, peer: str) -> Optional[str]:
    """IP del cliente según Cloudflare, o None si la app no está detrás del balanceador de Render."""
    if os.getenv("RENDER", "").lower() != "true":  # Render define esta variable en sus servicios
        return None
    peer_ip = _parse_ip(peer)
    connecting = _parse_ip(request.headers.get("CF-Connecting-IP") or "")
    if connecting is None or peer_ip is None or not any(peer_ip in net for net in INTERNAL_NETWORKS):
        return None

    if _has_valid_proxy_secret(request):
        # Se conectó Vercel. Cloudflare añadió su IP a la derecha de lo que mandó Vercel, así que
        # vale la última aparición; lo que quede más a la izquierda pudo inventarlo el visitante.
        chain = [_parse_ip(part) for part in (request.headers.get("X-Forwarded-For") or "").split(",")]
        for i in range(len(chain) - 1, 0, -1):
            if chain[i] == connecting:
                if chain[i - 1] is not None:
                    return str(chain[i - 1])
                break
        logger.warning("Petición de Vercel sin la IP del visitante en X-Forwarded-For; se agrupa por la de Vercel.")
    return str(connecting)


def get_client_ip(request: Request) -> str:
    """
    Resuelve la IP real del cliente sin confiar en cabeceras que el cliente pueda falsificar (P1.7).

    En Render la da Cloudflare (_render_client_ip). En otro caso se arma la cadena X-Forwarded-For + [par TCP] y se recorre desde la derecha descartando:
      1. los primeros N saltos, con N = TRUSTED_PROXY_HOPS (+1 si llega el secreto de Vercel);
      2. después, cualquier salto cuya IP esté en FORWARDED_ALLOW_IPS.
    La primera entrada que no se descarta es el cliente. Si es ilegible se usa el par TCP.
    """
    peer = request.client.host if request.client else "127.0.0.1"
    render_ip = _render_client_ip(request, peer)
    if render_ip:
        return render_ip

    forwarded = request.headers.get("X-Forwarded-For") or ""
    chain = [part.strip() for part in forwarded.split(",") if part.strip()]
    chain.append(peer)

    hops = _trusted_proxy_hops()
    if hops and _has_valid_proxy_secret(request):
        hops += 1  # el salto de Vercel también es de confianza
    trust_all, networks = _trusted_networks()

    def is_trusted(entry: str) -> bool:
        if trust_all:
            return True
        ip = _parse_ip(entry)
        return ip is not None and any(ip in net for net in networks)

    index = len(chain) - 1
    while index > 0 and (hops > 0 or is_trusted(chain[index])):
        index -= 1
        hops = max(0, hops - 1)

    client_ip = _parse_ip(chain[index])
    if client_ip is None:
        return peer
    return str(client_ip)


def client_ip_key(request: Request) -> str:
    """IP para contar intentos. En IPv6 se cuenta la red /64, que es lo que recibe cada conexión."""
    client_ip = get_client_ip(request)
    ip = _parse_ip(client_ip)
    if ip is not None and ip.version == 6 and ip.ipv4_mapped is None:
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return client_ip


if os.getenv("ENVIRONMENT", "").lower() == "production" and "*" in os.getenv("FORWARDED_ALLOW_IPS", ""):
    logger.warning(
        "FORWARDED_ALLOW_IPS='*' en producción: uvicorn y el rate limit tomarán la primera IP de "
        "X-Forwarded-For, que el cliente puede falsificar. Usa TRUSTED_PROXY_HOPS y PROXY_SHARED_SECRET."
    )


AUTH_RATE_LIMIT_IP_MAX = int(os.getenv("AUTH_RATE_LIMIT_IP_MAX", "5"))
AUTH_RATE_LIMIT_EMAIL_MAX = int(os.getenv("AUTH_RATE_LIMIT_EMAIL_MAX", "5"))
AUTH_RATE_LIMIT_WINDOW_SECONDS = float(os.getenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60.0"))

# Inicio de sesión: contraseñas incorrectas por cuenta dentro de la ventana.
LOGIN_CAPTCHA_AFTER = int(os.getenv("LOGIN_CAPTCHA_AFTER", "5"))      # a partir de aquí se pide captcha
LOGIN_LOCK_AFTER = int(os.getenv("LOGIN_LOCK_AFTER", "10"))           # a partir de aquí se bloquea la cuenta
LOGIN_WINDOW_SECONDS = float(os.getenv("LOGIN_WINDOW_SECONDS", "900"))
LOGIN_LOCK_SECONDS = float(os.getenv("LOGIN_LOCK_SECONDS", "900"))

RECORD_TTL_SECONDS = 7200.0  # los registros de intentos se borran pasadas 2 horas (ver PRIVACY.md)


def _now_ts() -> float:
    return time.time()


class AuthLimitError(HTTPException):
    """Error de límite con campos extra para la app (captcha_required, locked, retry_after).

    `detail` sigue siendo texto: las versiones ya instaladas de la app lo muestran tal cual.
    """
    def __init__(self, status_code: int, detail: str, extra: Dict[str, Any], headers: Optional[Dict[str, str]] = None):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.extra = extra


def _captcha_fields() -> Dict[str, Any]:
    return {"captcha_required": True, "captcha_site_key": captcha.site_key()}


def _captcha_error() -> AuthLimitError:
    return AuthLimitError(
        status.HTTP_403_FORBIDDEN,
        "Confirma que no eres un robot para continuar.",
        _captcha_fields(),
    )


def _locked_error(expires_ts: float) -> AuthLimitError:
    seconds = max(1, int(round(expires_ts - _now_ts())))
    minutes = max(1, -(-seconds // 60))
    return AuthLimitError(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Demasiados intentos fallidos. El acceso a esta cuenta está bloqueado por {minutes} min. "
        "También puedes restablecer tu contraseña.",
        {"locked": True, "retry_after": seconds},
        headers={"Retry-After": str(seconds)},
    )


def _email_key(email: str) -> str:
    return f"email:{email.strip().lower()}"[:255]  # tamaño de la columna


def _purge_old_records(db, now_ts: float):
    # login_lock guarda en timestamp la hora en que vence, así que también cae aquí 2 h después.
    db.query(RateLimitRecord).filter(RateLimitRecord.timestamp < now_ts - RECORD_TTL_SECONDS).delete(
        synchronize_session=False)
    db.commit()


@dataclass
class LoginAttempt:
    """Intento ya contado. Se confirma con fail() o se borra con succeed()."""
    email_key: str
    ip_record_id: int
    failures: int  # contraseñas incorrectas de la cuenta si este intento también falla

    def succeed(self):
        db = SessionLocal()
        try:
            db.query(RateLimitRecord).filter(RateLimitRecord.id == self.ip_record_id).delete()
            _clear_account(db, self.email_key)
            db.commit()
        finally:
            db.close()

    def fail(self) -> Dict[str, Any]:
        """Campos extra para la respuesta 401: qué pasará en el siguiente intento."""
        if self.failures >= _lock_threshold():
            db = SessionLocal()
            try:
                _create_lock(db, self.email_key)
            finally:
                db.close()
            return {"locked": True, "retry_after": int(LOGIN_LOCK_SECONDS)}
        if captcha.is_enabled() and self.failures >= LOGIN_CAPTCHA_AFTER:
            return _captcha_fields()
        return {}


def _lock_threshold() -> int:
    # Sin captcha configurado no hay paso intermedio: se bloquea donde se habría pedido.
    return LOGIN_LOCK_AFTER if captcha.is_enabled() else LOGIN_CAPTCHA_AFTER


def _create_lock(db, email_key: str) -> float:
    expires = _now_ts() + LOGIN_LOCK_SECONDS
    db.add(RateLimitRecord(key=email_key, action="login_lock", timestamp=expires))
    db.commit()
    logger.error("Inicio de sesión bloqueado por intentos fallidos: %s", mask_email(email_key.removeprefix("email:")))
    return expires


def _clear_account(db, email_key: str):
    db.query(RateLimitRecord).filter(
        RateLimitRecord.key == email_key, RateLimitRecord.action.in_(("login", "login_lock"))
    ).delete(synchronize_session=False)


def clear_login_failures(email: str):
    """Quita contador y bloqueo de una cuenta (tras restablecer la contraseña por correo)."""
    db = SessionLocal()
    try:
        _clear_account(db, _email_key(email))
        db.commit()
    finally:
        db.close()


def begin_login_attempt(request: Request, email: str, captcha_token: Optional[str] = None) -> LoginAttempt:
    """
    Cuenta el intento ANTES de comprobar la contraseña, para que una ráfaga de peticiones en
    paralelo no pueda saltarse el límite. Trata igual a correos que existen y que no.
    """
    now_ts = _now_ts()
    email_key = _email_key(email)
    ip_key = f"ip:{client_ip_key(request)}"

    db = SessionLocal()
    try:
        _purge_old_records(db, now_ts)

        last_lock = db.query(RateLimitRecord).filter(
            RateLimitRecord.key == email_key, RateLimitRecord.action == "login_lock"
        ).order_by(RateLimitRecord.timestamp.desc()).first()
        if last_lock and last_lock.timestamp > now_ts:
            raise _locked_error(last_lock.timestamp)

        mine = [RateLimitRecord(key=k, action="login", timestamp=now_ts) for k in (email_key, ip_key)]
        db.add_all(mine)
        db.commit()
        ids = [r.id for r in mine]

        def count(key: str, window: float) -> int:
            return db.query(RateLimitRecord).filter(
                RateLimitRecord.key == key, RateLimitRecord.action == "login",
                RateLimitRecord.timestamp >= now_ts - window,
            ).count()

        def discard():
            """Este intento no llegó a probar una contraseña: no cuenta."""
            db.query(RateLimitRecord).filter(RateLimitRecord.id.in_(ids)).delete(synchronize_session=False)
            db.commit()

        failures = count(email_key, LOGIN_WINDOW_SECONDS)
        ip_exceeded = count(ip_key, AUTH_RATE_LIMIT_WINDOW_SECONDS) > AUTH_RATE_LIMIT_IP_MAX

        if failures > _lock_threshold():
            discard()
            raise _locked_error(_create_lock(db, email_key))

        if captcha.is_enabled():
            if failures > LOGIN_CAPTCHA_AFTER or ip_exceeded or last_lock:
                if not captcha.verify(captcha_token):
                    discard()
                    raise _captcha_error()
        elif ip_exceeded:
            discard()
            raise _ip_limit_error()

        return LoginAttempt(email_key=email_key, ip_record_id=ids[1], failures=failures)
    finally:
        db.close()


def _ip_limit_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Demasiadas solicitudes: Demasiados intentos de acceso desde esta dirección IP. Por favor espera un minuto antes de reintentar.",
        headers={"Retry-After": str(int(AUTH_RATE_LIMIT_WINDOW_SECONDS))}
    )


class PersistentAuthAttemptsAdapter(defaultdict):
    """Adaptador de compatibilidad para auth_attempts que limpia la base de datos en tests."""
    def __init__(self):
        super().__init__(list)

    def clear(self):
        super().clear()
        try:
            db = SessionLocal()
            db.query(RateLimitRecord).filter(RateLimitRecord.action.in_(("auth", "login", "login_lock"))).delete()
            db.commit()
            db.close()
        except Exception:
            pass


auth_attempts = PersistentAuthAttemptsAdapter()


def check_auth_rate_limit(request: Request, email: Optional[str] = None, captcha_token: Optional[str] = None):
    """
    Aplica rate limit persistente en PostgreSQL/SQLite por IP y por Correo (P1.7).
    El límite por IP se supera con un captcha válido si está configurado: varias personas pueden
    compartir IP (red móvil, o los nodos del proxy) y no deben quedar bloqueadas entre sí.
    Tolerante a múltiples usuarios tras CGNAT / IP móvil mediante ventana deslizante independiente.
    """
    client_ip = client_ip_key(request)
    now_utc = datetime.now(timezone.utc)
    now_ts = now_utc.timestamp()
    window_start = now_ts - AUTH_RATE_LIMIT_WINDOW_SECONDS

    ip_key = f"ip:{client_ip}"
    email_key = _email_key(email) if email else None

    db = SessionLocal()
    try:
        # 1. Verificar límite por IP
        ip_count = db.query(RateLimitRecord).filter(
            RateLimitRecord.key == ip_key,
            RateLimitRecord.action == "auth",
            RateLimitRecord.timestamp >= window_start
        ).count()

        if ip_count >= AUTH_RATE_LIMIT_IP_MAX and not (captcha.is_enabled() and captcha.verify(captcha_token)):
            logger.error(f"Límite de intentos de autenticación excedido para IP {client_ip} ({ip_count} intentos). Operación bloqueada.")
            raise _captcha_error() if captcha.is_enabled() else _ip_limit_error()

        # 2. Verificar límite por Correo (anti-fuerza bruta distribuida sobre una misma cuenta)
        if email_key:
            email_count = db.query(RateLimitRecord).filter(
                RateLimitRecord.key == email_key,
                RateLimitRecord.action == "auth",
                RateLimitRecord.timestamp >= window_start
            ).count()

            if email_count >= AUTH_RATE_LIMIT_EMAIL_MAX:
                logger.error(f"Límite de intentos de autenticación excedido para la cuenta {mask_email(email)} ({email_count} intentos). Operación bloqueada.")
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Has agotado el límite de intentos permitidos para esta cuenta de correo. Por favor espera un minuto antes de volver a intentarlo.",
                    headers={"Retry-After": str(int(AUTH_RATE_LIMIT_WINDOW_SECONDS))}
                )

        # Registrar intento
        db.add(RateLimitRecord(key=ip_key, action="auth", timestamp=now_ts))
        if email_key:
            db.add(RateLimitRecord(key=email_key, action="auth", timestamp=now_ts))
        db.commit()

        _purge_old_records(db, now_ts)

    finally:
        db.close()


class UserScanQuotaManager:
    """
    Control de cuotas y rate limiting persistente en PostgreSQL (P1.7 / P2.15).
    Cuota diaria compartida entre escaneos y diagnósticos IA.
    Sobrevive reinicios de workers y se comparte entre múltiples procesos.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._usage = {}

    @classmethod
    def get_daily_limit(cls, subscription_tier: str = "free", is_admin: bool = False, is_premium: bool = False) -> int:
        if is_admin:
            return int(os.environ.get("SCAN_DAILY_LIMIT_ADMIN", "500"))
        if is_premium or subscription_tier == "premium":
            return int(os.environ.get("SCAN_DAILY_LIMIT_PREMIUM", "25"))
        return int(os.environ.get("SCAN_DAILY_LIMIT_FREE", "5"))

    def _get_daily_limit(self, subscription_tier: str, is_admin: bool) -> int:
        return self.get_daily_limit(subscription_tier=subscription_tier, is_admin=is_admin)

    def _get_burst_limit(self, subscription_tier: str, is_admin: bool) -> int:
        if is_admin or subscription_tier == "premium":
            return 15
        return 5

    def get_quota_info(self, user_id: int, subscription_tier: str, is_admin: bool) -> Dict[str, Any]:
        now_utc = datetime.now(timezone.utc)
        today_str = now_utc.strftime("%Y-%m-%d")
        daily_limit = self._get_daily_limit(subscription_tier, is_admin)

        tomorrow_utc = datetime.combine(now_utc.date() + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        reset_seconds = max(1, int((tomorrow_utc - now_utc).total_seconds()))

        db = SessionLocal()
        try:
            record = db.query(UserDailyQuota).filter(
                UserDailyQuota.user_id == user_id,
                UserDailyQuota.date == today_str
            ).first()
            used = record.count if record else 0
        finally:
            db.close()

        remaining = max(0, daily_limit - used)
        return {
            "tier": "admin" if is_admin else subscription_tier,
            "daily_quota": daily_limit,
            "used_today": used,
            "remaining_today": remaining,
            "reset_seconds": reset_seconds
        }

    def check_and_consume(self, user_id: int, subscription_tier: str, is_admin: bool, request: Optional[Request] = None) -> Dict[str, Any]:
        now_utc = datetime.now(timezone.utc)
        now_ts = now_utc.timestamp()
        today_str = now_utc.strftime("%Y-%m-%d")
        daily_limit = self._get_daily_limit(subscription_tier, is_admin)
        burst_limit = self._get_burst_limit(subscription_tier, is_admin)

        tomorrow_utc = datetime.combine(now_utc.date() + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        reset_seconds = max(1, int((tomorrow_utc - now_utc).total_seconds()))

        db = SessionLocal()
        try:
            # 1. Verificar cuota diaria compartida persistida en BD
            record = db.query(UserDailyQuota).filter(
                UserDailyQuota.user_id == user_id,
                UserDailyQuota.date == today_str
            ).with_for_update().first() if db.bind.dialect.name != "sqlite" else db.query(UserDailyQuota).filter(
                UserDailyQuota.user_id == user_id,
                UserDailyQuota.date == today_str
            ).first()

            current_count = record.count if record else 0
            if current_count >= daily_limit:
                tier_msg = "plan gratuito" if subscription_tier == "free" and not is_admin else "plan actual"
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Has alcanzado tu límite diario de {daily_limit} escaneos y operaciones IA en el {tier_msg}. "
                        f"Tu cuota se reiniciará a las 00:00 UTC ({reset_seconds // 3600}h {(reset_seconds % 3600) // 60}m restantes), "
                        f"o puedes actualizar a Premium para ampliar tu límite."
                    ),
                    headers={
                        "X-RateLimit-Limit": str(daily_limit),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(reset_seconds)
                    }
                )

            # 2. Verificar burst limit por usuario (últimos 60s) en BD
            user_burst_key = f"burst_user:{user_id}"
            user_burst_count = db.query(RateLimitRecord).filter(
                RateLimitRecord.key == user_burst_key,
                RateLimitRecord.action == "ai_burst",
                RateLimitRecord.timestamp >= (now_ts - 60.0)
            ).count()

            if user_burst_count >= burst_limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Demasiadas peticiones de IA en poco tiempo. Por favor espera un minuto antes de reintentar.",
                    headers={
                        "X-RateLimit-Limit": str(daily_limit),
                        "X-RateLimit-Remaining": str(max(0, daily_limit - current_count)),
                        "X-RateLimit-Reset": str(reset_seconds),
                        "Retry-After": "60"
                    }
                )

            # 3. Verificar burst limit por IP (si request está disponible) en BD
            if request:
                client_ip = client_ip_key(request)
                ip_burst_key = f"burst_ip:{client_ip}"
                ip_burst_count = db.query(RateLimitRecord).filter(
                    RateLimitRecord.key == ip_burst_key,
                    RateLimitRecord.action == "ai_burst",
                    RateLimitRecord.timestamp >= (now_ts - 60.0)
                ).count()
                if ip_burst_count >= 30:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Demasiadas peticiones desde tu dirección IP. Por favor espera un minuto.",
                        headers={"Retry-After": "60"}
                    )
                db.add(RateLimitRecord(key=ip_burst_key, action="ai_burst", timestamp=now_ts))

            # 4. Consumir y persistir en BD
            if record:
                record.count += 1
                record.updated_at = datetime.now(timezone.utc)
            else:
                record = UserDailyQuota(user_id=user_id, date=today_str, count=1)
                db.add(record)

            db.add(RateLimitRecord(key=user_burst_key, action="ai_burst", timestamp=now_ts))
            db.commit()

            new_count = current_count + 1
            remaining = max(0, daily_limit - new_count)
            return {
                "tier": "admin" if is_admin else subscription_tier,
                "daily_quota": daily_limit,
                "used_today": new_count,
                "remaining_today": remaining,
                "reset_seconds": reset_seconds
            }
        finally:
            db.close()

    def reset_for_tests(self):
        with self._lock:
            self._usage.clear()
        try:
            db = SessionLocal()
            db.query(UserDailyQuota).delete()
            db.query(RateLimitRecord).delete()
            db.commit()
            db.close()
        except Exception:
            pass


scan_quota_manager = UserScanQuotaManager()
