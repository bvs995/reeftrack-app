"""
AquaReef - Sensores (ESP32): registro de dispositivos y recepción de lecturas automáticas.

Flujo:
  1. El usuario crea un dispositivo para un acuario (POST /api/devices) y recibe un token
     que solo se muestra esa vez. En la base se guarda solo su hash SHA-256.
  2. El ESP32 manda sus lecturas a POST /api/device/readings con `Authorization: Bearer <token>`.
  3. La app consulta GET /api/tanks/{tank_id}/sensor-readings para mostrar la última lectura
     y la gráfica.
"""
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.database import get_db
from backend.sensor_alerts import notify_sensor_alerts
from backend.models import (
    SensorDevice,
    SensorDeviceCreate,
    SensorDeviceCreatedResponse,
    SensorDeviceResponse,
    SensorReading,
    SensorReadingIn,
    SensorReadingResponse,
    Tank,
    User,
)

logger = logging.getLogger("aquapulse.devices")

router = APIRouter(tags=["Sensores"])

TOKEN_PREFIX = "arsd_"            # "AquaReef sensor device"
MAX_DEVICES_PER_USER = 10
MIN_SECONDS_BETWEEN_READINGS = 20  # el firmware manda cada 5 min; esto frena un bucle desbocado
RETENTION_DAYS = 90
REPORT_INTERVAL_SECONDS = 300      # se le sugiere al firmware en cada respuesta
MAX_POINTS = 500                   # tope de puntos que se devuelven para la gráfica


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite devuelve fechas sin zona; se interpretan como UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _owned_tank(db: Session, tank_id: int, user: User) -> Tank:
    tank = db.query(Tank).filter(Tank.id == tank_id, Tank.user_id == user.id).first()
    if not tank:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Acuario no encontrado.")
    return tank


def _device_from_request(request: Request, db: Session) -> SensorDevice:
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token.startswith(TOKEN_PREFIX):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Falta el token del dispositivo.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    device = (
        db.query(SensorDevice)
        .filter(SensorDevice.token_hash == _hash_token(token), SensorDevice.revoked_at.is_(None))
        .first()
    )
    if not device:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de dispositivo inválido o dado de baja.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return device


# ------------------------------------------------------------------ usuario (JWT)

@router.post(
    "/api/devices",
    response_model=SensorDeviceCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un sensor AquaReef para un acuario (el token solo se muestra una vez)",
)
def create_device(
    payload: SensorDeviceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, payload.tank_id, current_user)
    active = (
        db.query(SensorDevice)
        .filter(SensorDevice.user_id == current_user.id, SensorDevice.revoked_at.is_(None))
        .count()
    )
    if active >= MAX_DEVICES_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Puedes tener hasta {MAX_DEVICES_PER_USER} sensores activos. Da de baja alguno primero.",
        )

    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    device = SensorDevice(
        user_id=current_user.id,
        tank_id=payload.tank_id,
        name=payload.name,
        token_hash=_hash_token(token),
        token_prefix=token[: len(TOKEN_PREFIX) + 4],
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    logger.info("Sensor %s creado para el acuario %s (usuario %s).", device.id, device.tank_id, current_user.id)
    return SensorDeviceCreatedResponse(**SensorDeviceResponse.model_validate(device).model_dump(), token=token)


@router.get(
    "/api/devices",
    response_model=list[SensorDeviceResponse],
    summary="Listar los sensores activos del usuario",
)
def list_devices(
    tank_id: Optional[int] = Query(None, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(SensorDevice).filter(
        SensorDevice.user_id == current_user.id, SensorDevice.revoked_at.is_(None)
    )
    if tank_id is not None:
        q = q.filter(SensorDevice.tank_id == tank_id)
    return q.order_by(SensorDevice.created_at.asc()).all()


@router.delete(
    "/api/devices/{device_id}",
    summary="Dar de baja un sensor: su token deja de funcionar y se conservan sus lecturas",
)
def revoke_device(
    device_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = (
        db.query(SensorDevice)
        .filter(
            SensorDevice.id == device_id,
            SensorDevice.user_id == current_user.id,
            SensorDevice.revoked_at.is_(None),
        )
        .first()
    )
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sensor no encontrado.")
    device.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "success", "message": "Sensor dado de baja. Su token ya no funciona."}


@router.get(
    "/api/tanks/{tank_id}/sensor-readings",
    summary="Última lectura y serie reciente de los sensores de un acuario",
)
def get_sensor_readings(
    tank_id: int,
    hours: int = Query(24, ge=1, le=24 * 30),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, tank_id, current_user)
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = (
        db.query(SensorReading)
        .filter(SensorReading.tank_id == tank_id, SensorReading.user_id == current_user.id,
                SensorReading.recorded_at >= since)
        .order_by(SensorReading.recorded_at.asc())
        .all()
    )
    latest_row = (
        db.query(SensorReading)
        .filter(SensorReading.tank_id == tank_id, SensorReading.user_id == current_user.id)
        .order_by(SensorReading.recorded_at.desc())
        .first()
    )
    if len(rows) > MAX_POINTS:  # se adelgaza la serie para la gráfica, conservando la última
        step = len(rows) / MAX_POINTS
        rows = [rows[int(i * step)] for i in range(MAX_POINTS - 1)] + [rows[-1]]

    def out(r: SensorReading) -> dict:
        data = SensorReadingResponse.model_validate(r).model_dump()
        data["recorded_at"] = _as_utc(r.recorded_at).isoformat()
        return data

    devices = (
        db.query(SensorDevice)
        .filter(SensorDevice.tank_id == tank_id, SensorDevice.user_id == current_user.id,
                SensorDevice.revoked_at.is_(None))
        .all()
    )
    return {
        "tank_id": tank_id,
        "hours": hours,
        "has_devices": bool(devices),
        "latest": out(latest_row) if latest_row else None,
        "readings": [out(r) for r in rows],
        "devices": [
            {
                "id": d.id,
                "name": d.name,
                "last_seen_at": _as_utc(d.last_seen_at).isoformat() if d.last_seen_at else None,
            }
            for d in devices
        ],
    }


# ------------------------------------------------------------------ dispositivo (token propio)

@router.post(
    "/api/device/readings",
    status_code=status.HTTP_201_CREATED,
    summary="Recibir una lectura de un sensor AquaReef (autenticación con el token del dispositivo)",
)
def receive_reading(
    payload: SensorReadingIn,
    request: Request,
    db: Session = Depends(get_db),
):
    device = _device_from_request(request, db)
    now = datetime.now(timezone.utc)

    last = _as_utc(device.last_seen_at)
    if last and (now - last).total_seconds() < MIN_SECONDS_BETWEEN_READINGS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Demasiado seguido: espera al menos {MIN_SECONDS_BETWEEN_READINGS} s entre lecturas.",
            headers={"Retry-After": str(MIN_SECONDS_BETWEEN_READINGS)},
        )

    # La hora la pone el servidor: el ESP32 no tiene reloj fiable.
    reading = SensorReading(
        device_id=device.id,
        tank_id=device.tank_id,
        user_id=device.user_id,
        recorded_at=now,
        temperature=payload.temperature,
        ph=payload.ph,
        ph_calibrated=payload.ph_calibrated,
        level_cm=payload.level_cm,
    )
    db.add(reading)
    device.last_seen_at = now
    db.query(SensorReading).filter(
        SensorReading.device_id == device.id,
        SensorReading.recorded_at < now - timedelta(days=RETENTION_DAYS),
    ).delete(synchronize_session=False)
    db.commit()

    # Alertas en vivo (temperatura, pH, nivel): nunca deben impedir guardar la lectura
    try:
        tank = db.query(Tank).filter(Tank.id == device.tank_id).first()
        if tank:
            notify_sensor_alerts(db, device, tank, now)
    except Exception as exc:
        db.rollback()
        logger.error("Error evaluando alertas del sensor %s: %s", device.id, exc)
    return {"status": "ok", "next_report_in_s": REPORT_INTERVAL_SECONDS}
