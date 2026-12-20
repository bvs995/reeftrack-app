"""
AquaReef - Alertas del sensor en vivo.

Lo que de verdad mata un acuario en horas, y que una prueba manual semanal no ve:
  * temp_high / temp_low: 3 lecturas seguidas (~15 min) fuera del rango aceptable del perfil
    (un calentador pegado o apagado).
  * ph: 3 lecturas seguidas fuera del rango aceptable, solo si la sonda está calibrada.
  * level_low: el agua bajó más de 2 cm respecto de lo normal de los últimos días
    (el ATO no repuso o hay una fuga). level_cm es la distancia del sensor al agua: sube si el agua baja.
  * offline: el sensor no manda lecturas hace más de 30 minutos.

Cada alerta se notifica por push como mucho una vez cada REPEAT_HOURS mientras siga activa; el estado
se guarda en sensor_devices.alert_state.
"""
import json
import logging
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.marine_profiles import alert_bounds, get_marine_profile
from backend.models import SensorDevice, SensorReading, Tank

logger = logging.getLogger("aquareef.sensor_alerts")

CONSECUTIVE = 3
OFFLINE_MINUTES = 30
OFFLINE_GIVE_UP_HOURS = 48      # después de esto no se insiste (sensor guardado o desconectado a propósito)
LEVEL_DROP_CM = 2.0
LEVEL_BASELINE_DAYS = 3
LEVEL_MIN_BASELINE = 30
REPEAT_HOURS = 3


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _bounds(tank: Tank, key: str):
    profile = get_marine_profile(getattr(tank, "reef_profile", None) or getattr(tank, "tank_type", None))
    spec = (profile.get("targets") or {}).get(key)
    if not spec:
        return None, None
    return alert_bounds(spec)


def evaluate_sensor_alerts(db: Session, device: SensorDevice, tank: Tank, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Alertas activas ahora mismo para este sensor (sin enviar nada)."""
    now = now or datetime.now(timezone.utc)
    alerts: List[Dict[str, Any]] = []
    last_seen = _aware(device.last_seen_at)

    if last_seen is None:
        return alerts
    minutes = (now - last_seen).total_seconds() / 60
    if minutes > OFFLINE_MINUTES:
        hours = minutes / 60
        when = f"{int(minutes)} min" if minutes < 120 else f"{hours:.0f} h"
        alerts.append({
            "kind": "offline", "type": "warning",
            "title": "El sensor no envía datos",
            "message": f"{device.name} no manda lecturas desde hace {when}. Revisa la corriente y el wifi.",
        })
        return alerts  # sin datos frescos no se evalúa lo demás

    recent = (
        db.query(SensorReading)
        .filter(SensorReading.device_id == device.id)
        .order_by(SensorReading.recorded_at.desc())
        .limit(CONSECUTIVE)
        .all()
    )
    if len(recent) < CONSECUTIVE:
        return alerts

    lo, hi = _bounds(tank, "temperature")
    temps = [r.temperature for r in recent]
    if lo is not None and all(t is not None for t in temps):
        if all(t > hi for t in temps):
            alerts.append({"kind": "temp_high", "type": "danger", "title": "Temperatura alta",
                           "message": f"El agua está en {temps[0]:.1f} °C desde hace ~15 min (máximo {hi:g} °C). Revisa el calentador y la ventilación."})
        elif all(t < lo for t in temps):
            alerts.append({"kind": "temp_low", "type": "danger", "title": "Temperatura baja",
                           "message": f"El agua está en {temps[0]:.1f} °C desde hace ~15 min (mínimo {lo:g} °C). Revisa el calentador."})

    plo, phi = _bounds(tank, "ph")
    phs = [r.ph for r in recent]
    if plo is not None and all(p is not None for p in phs) and all(r.ph_calibrated for r in recent):
        if all(p > phi for p in phs) or all(p < plo for p in phs):
            alerts.append({"kind": "ph", "type": "warning", "title": "pH fuera de rango",
                           "message": f"El sensor marca pH {phs[0]:.2f} desde hace ~15 min (aceptable {plo:g}–{phi:g}). Confírmalo con una prueba."})

    levels = [r.level_cm for r in recent]
    if all(lv is not None for lv in levels):
        since = now - timedelta(days=LEVEL_BASELINE_DAYS)
        until = now - timedelta(hours=1)
        base = [
            r.level_cm for r in db.query(SensorReading.level_cm)
            .filter(SensorReading.device_id == device.id, SensorReading.level_cm.isnot(None),
                    SensorReading.recorded_at >= since, SensorReading.recorded_at < until)
            .all()
        ]
        if len(base) >= LEVEL_MIN_BASELINE:
            normal = statistics.median(base)
            drop = min(levels) - normal
            if drop > LEVEL_DROP_CM:
                alerts.append({"kind": "level_low", "type": "warning", "title": "Nivel de agua bajo",
                               "message": f"El agua bajó {drop:.1f} cm respecto de lo normal. Revisa el ATO (reposición) y que no haya fugas."})
    return alerts


def _load_state(device: SensorDevice) -> Dict[str, str]:
    try:
        data = json.loads(device.alert_state or "{}")
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def notify_sensor_alerts(db: Session, device: SensorDevice, tank: Tank, now: Optional[datetime] = None) -> int:
    """Evalúa y envía push de las alertas nuevas (o que siguen activas tras REPEAT_HOURS). Devuelve cuántas envió."""
    from backend.push_service import send_push_to_user  # evita import circular

    now = now or datetime.now(timezone.utc)
    alerts = evaluate_sensor_alerts(db, device, tank, now)
    state = _load_state(device)
    active = {a["kind"] for a in alerts}
    sent = 0

    for a in alerts:
        if a["kind"] == "offline":
            last_seen = _aware(device.last_seen_at)
            if last_seen and (now - last_seen) > timedelta(hours=OFFLINE_GIVE_UP_HOURS):
                continue
        prev = state.get(a["kind"])
        prev_dt = _aware(datetime.fromisoformat(prev)) if prev else None
        if prev_dt and (now - prev_dt) < timedelta(hours=REPEAT_HOURS):
            continue
        try:
            send_push_to_user(db, device.user_id, f"⚠️ {a['title']}: {tank.name}", a["message"][:200],
                              url="/?tab=dashboard", tag=f"sensor-{a['kind']}", filter_type="alerts")
            sent += 1
        except Exception as exc:  # nunca romper la recepción de lecturas
            logger.error("No se pudo enviar alerta del sensor %s: %s", device.id, exc)
        state[a["kind"]] = now.isoformat()

    # Lo que ya no está activo se olvida: si vuelve a pasar, se avisa de inmediato
    state = {k: v for k, v in state.items() if k in active}
    new_state = json.dumps(state) if state else None
    if new_state != device.alert_state:
        device.alert_state = new_state
        db.commit()
    return sent


def check_all_offline_sensors(db: Session, now: Optional[datetime] = None) -> Dict[str, int]:
    """Para el cron: revisa sensores activos que dejaron de mandar datos."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=OFFLINE_MINUTES)
    give_up = now - timedelta(hours=OFFLINE_GIVE_UP_HOURS)
    devices = (
        db.query(SensorDevice)
        .filter(SensorDevice.revoked_at.is_(None), SensorDevice.last_seen_at.isnot(None),
                SensorDevice.last_seen_at < cutoff, SensorDevice.last_seen_at > give_up)
        .all()
    )
    sent = 0
    for d in devices:
        tank = db.query(Tank).filter(Tank.id == d.tank_id).first()
        if tank:
            sent += notify_sensor_alerts(db, d, tank, now)
    return {"checked": len(devices), "sent": sent}
