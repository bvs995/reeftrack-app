"""
AquaReef - Modo ciclado para acuarios nuevos.

Un acuario nuevo necesita que se formen las bacterias que convierten amoníaco -> nitrito -> nitrato.
Agregar peces antes de eso es la causa más común de muertes en principiantes. Aquí se estima en qué
etapa va el ciclo con las mediciones de amoníaco, nitrito y nitrato desde que se activó el modo.

Criterio de ciclo completo (conservador): las dos últimas pruebas de amoníaco y nitrito, separadas
al menos ~2 días, salen en cero (≤ 0.1 ppm) y ya apareció nitrato. Nunca se indican dosis de productos.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from backend.latest_values import value_of

ZERO_PPM = 0.1          # una lectura "0" de kit de gotas o un fotómetro muy bajo
HIGH_PPM = 0.25
CONFIRM_GAP = timedelta(hours=44)
TYPICAL_DAYS = "4 a 6 semanas"


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def cycle_status(tank: Any, measurements: Iterable[Any], now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """Estado del ciclo si el modo está activo; None si no."""
    start = _aware(getattr(tank, "cycling_started_at", None))
    if start is None or getattr(tank, "cycling_completed_at", None) is not None:
        return None
    now = now or datetime.now(timezone.utc)
    days = max(0, (now - start).days)

    tests: List[Dict[str, Any]] = []
    nitrate_seen = False
    last_nitrate = None
    for m in measurements:
        ts = _aware(getattr(m, "timestamp", None))
        if ts is None or ts < start - timedelta(hours=1):
            continue
        nh3, no2, no3 = value_of(m, "ammonia"), value_of(m, "nitrite"), value_of(m, "nitrate")
        if no3 is not None:
            last_nitrate = float(no3)
            if no3 > 0:
                nitrate_seen = True
        if nh3 is not None or no2 is not None:
            tests.append({"ts": ts, "ammonia": nh3, "nitrite": no2})
    tests.sort(key=lambda t: t["ts"])

    last = tests[-1] if tests else None
    last_vals = {
        "ammonia": None if last is None else last["ammonia"],
        "nitrite": None if last is None else last["nitrite"],
        "nitrate": last_nitrate,
    }
    base = {
        "active": True,
        "started_at": start.isoformat(),
        "days": days,
        "typical": TYPICAL_DAYS,
        "last": last_vals,
        "ready": False,
    }

    if last is None:
        return {**base, "stage": "sin_datos", "title": "Empieza a medir",
                "message": "Mide amoníaco y nitrito cada 2–3 días para seguir el ciclo.",
                "next_step": "Registra tu primera medición de amoníaco y nitrito."}

    def is_zero(v):
        return v is not None and v <= ZERO_PPM

    both = [t for t in tests if t["ammonia"] is not None and t["nitrite"] is not None]
    if len(both) >= 2:
        a, b = both[-2], both[-1]
        if (b["ts"] - a["ts"]) >= CONFIRM_GAP and all(is_zero(t["ammonia"]) and is_zero(t["nitrite"]) for t in (a, b)):
            if nitrate_seen:
                return {**base, "stage": "listo", "ready": True, "title": "Ciclo completo",
                        "message": "Amoníaco y nitrito en cero en dos pruebas seguidas, y ya hay nitrato: las bacterias están trabajando.",
                        "next_step": "Agrega peces poco a poco (pocos a la vez, con semanas entre cada grupo) y sigue midiendo."}
            return {**base, "stage": "casi", "title": "Casi listo",
                    "message": "Amoníaco y nitrito en cero en dos pruebas seguidas.",
                    "next_step": "Mide también el nitrato: si ya aparece, el ciclo está completo."}

    nh3, no2 = last["ammonia"], last["nitrite"]
    if no2 is not None and no2 > HIGH_PPM:
        return {**base, "stage": "nitrito", "title": "Etapa de nitrito",
                "message": "El amoníaco ya se está convirtiendo en nitrito. Es la etapa más larga: suele durar de 1 a 3 semanas.",
                "next_step": "Sigue midiendo cada 2–3 días. No agregues peces todavía."}
    if nh3 is not None and nh3 > HIGH_PPM:
        return {**base, "stage": "amoniaco", "title": "Etapa de amoníaco",
                "message": "Hay amoníaco y todavía poco nitrito: es normal en las primeras 1–2 semanas.",
                "next_step": "Sigue midiendo cada 2–3 días. No agregues peces todavía."}
    if is_zero(nh3) and is_zero(no2):
        return {**base, "stage": "confirmar", "title": "Por confirmar",
                "message": "Amoníaco y nitrito en cero en la última prueba.",
                "next_step": "Repite la prueba en 2 días (amoníaco, nitrito y nitrato) para confirmar."}
    return {**base, "stage": "en_proceso", "title": "En proceso",
            "message": "El ciclo está avanzando.",
            "next_step": "Mide amoníaco, nitrito y nitrato cada 2–3 días."}
