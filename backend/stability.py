"""
Matriz de estabilidad biológica de un acuario.

Reemplaza el valor fijo anterior (88 si la alcalinidad estaba bien, 72 en cualquier otro caso).
Cada parámetro que el perfil del acuario considera relevante y que tiene una medición de los
últimos 30 días se califica de 0 a 100 con dos componentes:

1. Rango (75 %): qué tan cerca está la última lectura de la meta del perfil.
   - Dentro del rango: de 100 (en la meta) a 85 (en el borde del rango).
   - Fuera del rango: desde 70 justo afuera hasta 0 cuando se aleja un ancho de rango completo.
   - Se descuenta el margen de error del kit (backend/uncertainty.py): una lectura que solo
     cae fuera por el margen del kit cuenta como "en el borde", no como fuera.
2. Variación (25 %): cuánto se movió el parámetro en los últimos 14 días, comparado con el
   ancho de su rango seguro (también descontando el margen de error). Si solo hay una lectura
   en ese periodo, el parámetro se califica únicamente por rango.

El puntaje global es el promedio ponderado; los parámetros más peligrosos pesan más. Además,
si el amoníaco o el nitrito están fuera de rango el puntaje no pasa de 40, y si la temperatura
o la salinidad están fuera, no pasa de 60. Los parámetros sin medir no bajan el puntaje, pero
sí la confianza.
"""
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from backend.latest_values import value_of
from backend.uncertainty import get_kit_error_for_parameter
from backend.models import salinity_to_sg
from backend.ammonia import free_ammonia

# clave del perfil -> clave de backend/latest_values.py
PROFILE_TO_PARAM = {
    "salinity": "salinity",
    "temperature": "temperature",
    "ph": "ph",
    "kh": "kh",
    "calcium": "calcium",
    "magnesium": "magnesium",
    "nitrate": "nitrate",
    "phosphate": "phosphate",
    "ammonia": "ammonia",
    "nitrite": "nitrite",
    "gh_dgh": "gh",
}

WEIGHTS = {
    "ammonia": 3.0,
    "nitrite": 3.0,
    "temperature": 3.0,
    "salinity": 3.0,
    "ph": 2.0,
    "kh": 2.0,
    "nitrate": 2.0,
    "phosphate": 2.0,
    "calcium": 1.5,
    "magnesium": 1.0,
    "gh_dgh": 1.0,
}

NAMES = {
    "salinity": "Salinidad",
    "temperature": "Temperatura",
    "ph": "pH",
    "kh": "Alcalinidad (KH)",
    "calcium": "Calcio",
    "magnesium": "Magnesio",
    "nitrate": "Nitrato (NO₃)",
    "phosphate": "Fosfato (PO₄)",
    "ammonia": "Amoníaco",
    "nitrite": "Nitrito (NO₂)",
    "gh_dgh": "Dureza general (GH)",
}

UNITS = {
    "salinity": "SG",
    "temperature": "°C",
    "ph": "",
    "kh": "dKH",
    "calcium": "ppm",
    "magnesium": "ppm",
    "nitrate": "ppm",
    "phosphate": "ppm",
    "ammonia": "ppm",
    "nitrite": "ppm",
    "gh_dgh": "dGH",
}

MAX_AGE_DAYS = 30
VARIATION_DAYS = 14
RANGE_WEIGHT = 0.75


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _nearest_value(measurements: List[Any], param: str, ts: datetime, within_hours: float = 24.0) -> Optional[float]:
    best, best_dt = None, None
    for m in measurements:
        val = value_of(m, param)
        mts = _aware(getattr(m, "timestamp", None))
        if val is None or mts is None:
            continue
        dt = abs((mts - ts).total_seconds())
        if dt <= within_hours * 3600 and (best_dt is None or dt < best_dt):
            best, best_dt = float(val), dt
    return best


def _label(score: Optional[int]) -> str:
    if score is None:
        return "Sin datos"
    if score >= 85:
        return "Estable"
    if score >= 70:
        return "Atención"
    if score >= 50:
        return "Inestable"
    return "Crítico"


def _range_score(
    v: float, lo: float, hi: float, target: float, err: float, width: float,
    ok_lo: Optional[float] = None, ok_hi: Optional[float] = None,
) -> (float, str):
    """Puntaje por rango. Ideal (lo–hi): 100 en la meta a 85 en el borde. Fuera del ideal solo por el
    margen del kit: 85. Dentro del rango aceptable (ok_lo–ok_hi): de 80 junto al ideal a 60 en el
    borde aceptable, sin riesgo inmediato. Más allá: de 55 hacia 0 (fuera de rango)."""
    outside = max(0.0, lo - v, v - hi)
    if outside == 0.0:
        half = width / 2.0 or 1.0
        d = min(1.0, abs(v - target) / half)
        return 100.0 - 15.0 * d, "en_rango"
    outside_eff = max(0.0, outside - err)
    if outside_eff == 0.0:
        return 85.0, "en_margen"
    ok_lo = lo if ok_lo is None else min(ok_lo, lo)
    ok_hi = hi if ok_hi is None else max(ok_hi, hi)
    if ok_lo < lo or ok_hi > hi:
        if v < lo:
            band, beyond = lo - ok_lo, ok_lo - v
        else:
            band, beyond = ok_hi - hi, v - ok_hi
        if band > 0 and beyond - err <= 0:
            frac = min(1.0, max(0.0, outside_eff / band))
            return 80.0 - 20.0 * frac, "aceptable"
        if band > 0:
            beyond_eff = max(0.0, beyond - err)
            return max(0.0, 55.0 - 55.0 * beyond_eff / width), "fuera"
    return max(0.0, 70.0 - 70.0 * outside_eff / width), "fuera"


def compute_stability(
    measurements_oldest_first: Iterable[Any],
    targets: Dict[str, Any],
    visible_fields: Dict[str, bool],
    now: Optional[datetime] = None,
    cycling: bool = False,
) -> Dict[str, Any]:
    """cycling=True (acuario ciclando): amoníaco y nitrito altos son lo esperado y no ponen tope."""
    now = now or datetime.now(timezone.utc)
    measurements = list(measurements_oldest_first)
    rows: List[Dict[str, Any]] = []
    caps: List[str] = []
    w_total = 0.0
    w_measured = 0.0
    weighted = 0.0

    for p_key, param in PROFILE_TO_PARAM.items():
        if not visible_fields.get(p_key, False) or p_key not in targets:
            continue
        spec = targets[p_key] or {}
        if spec.get("min") is None or spec.get("max") is None:
            continue
        lo, hi = float(spec["min"]), float(spec["max"])
        target = float(spec.get("target", (lo + hi) / 2.0))
        width = hi - lo if hi > lo else max(abs(hi), 1.0) * 0.1
        weight = WEIGHTS.get(p_key, 1.0)
        w_total += weight

        series = []
        for m in measurements:
            val = value_of(m, param)
            ts = _aware(getattr(m, "timestamp", None))
            if val is not None and ts is not None:
                series.append((ts, float(val)))

        row: Dict[str, Any] = {
            "parameter": p_key,
            "name": NAMES.get(p_key, p_key),
            "unit": UNITS.get(p_key, ""),
            "min": lo,
            "max": hi,
            "ok_min": spec.get("ok_min"),
            "ok_max": spec.get("ok_max"),
            "target": target,
            "weight": weight,
            "value": None,
            "error": None,
            "range_score": None,
            "variation_score": None,
            "score": None,
            "readings": 0,
            "age_days": None,
            "status": "sin_medir",
        }

        if not series:
            rows.append(row)
            continue

        if p_key == "salinity":
            series = [(t, salinity_to_sg(x)) for t, x in series]
        last_ts, v = series[-1]
        age = (now - last_ts).total_seconds() / 86400.0
        row["value"] = v
        row["age_days"] = round(age, 1)
        if age > MAX_AGE_DAYS:
            row["status"] = "desactualizado"
            rows.append(row)
            continue

        err = get_kit_error_for_parameter(p_key, v)
        if p_key == "salinity" and 0.9 < v < 1.1:
            err = 0.001  # densidad (SG): el margen en ppt no aplica
        v_eval = v
        if p_key == "ammonia":
            # NH3 libre con el pH y la temperatura medidos más cerca (hasta 24 h) de esa lectura
            ph_near = _nearest_value(measurements, "ph", last_ts)
            t_near = _nearest_value(measurements, "temperature", last_ts)
            free = free_ammonia(v, ph_near, t_near, marine="salinity" in targets)
            if free is not None:
                row["free_nh3"] = round(free, 4)
                if spec.get("basis") == "free_nh3" and v > 0:
                    # El límite del perfil es para NH3 libre (agua dulce): se evalúa la parte tóxica
                    err = err * (free / v)
                    v_eval = free
                    row["evaluated_as"] = "free_nh3"
        r_score, r_status = _range_score(v_eval, lo, hi, target, err, width, spec.get("ok_min"), spec.get("ok_max"))

        recent = [x for t, x in series if (last_ts - t) <= timedelta(days=VARIATION_DAYS)]
        var_score = None
        if len(recent) >= 2:
            swing = max(recent) - min(recent)
            swing_eff = max(0.0, swing - err * math.sqrt(2))
            var_score = max(0.0, 100.0 - 100.0 * swing_eff / width)

        score = r_score if var_score is None else RANGE_WEIGHT * r_score + (1 - RANGE_WEIGHT) * var_score

        row.update({
            "error": err,
            "range_score": round(r_score),
            "variation_score": None if var_score is None else round(var_score),
            "score": round(score),
            "readings": len(recent),
            "status": r_status,
        })
        rows.append(row)

        w_measured += weight
        weighted += weight * score
        if r_status == "fuera":
            if p_key in ("ammonia", "nitrite") and cycling:
                pass
            elif p_key in ("ammonia", "nitrite"):
                caps.append(f"{NAMES.get(p_key, p_key)} fuera de rango: el puntaje no puede pasar de 40.")
            elif p_key in ("temperature", "salinity"):
                caps.append(f"{NAMES.get(p_key, p_key)} fuera de rango: el puntaje no puede pasar de 60.")

    if w_measured == 0:
        return {
            "score": None,
            "label": _label(None),
            "confidence": "baja",
            "coverage": 0.0,
            "measured": 0,
            "expected": len(rows),
            "rows": rows,
            "caps": [],
        }

    score = weighted / w_measured
    for c in caps:
        score = min(score, 40.0 if "40" in c else 60.0)
    score_i = int(round(score))

    coverage = w_measured / w_total if w_total else 0.0
    measured = sum(1 for r in rows if r["score"] is not None)
    if coverage >= 0.75:
        confidence = "alta"
    elif coverage >= 0.4:
        confidence = "media"
    else:
        confidence = "baja"

    return {
        "score": score_i,
        "label": "Ciclando" if cycling else _label(score_i),
        "confidence": confidence,
        "coverage": round(coverage, 2),
        "measured": measured,
        "expected": len(rows),
        "rows": rows,
        "caps": caps,
    }
