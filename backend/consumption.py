"""
AquaReef - Calculadora de consumo diario (KH, calcio y magnesio).

Cuánto consume el acuario por día no se ve directo en la gráfica: los cambios de agua y la
dosificación lo tapan. Aquí:

  1. Se toma la historia de la ventana elegida y se parte en tramos en cada cambio de agua
     (un cambio de agua mueve los valores de golpe y no es consumo).
  2. Se calcula una pendiente común a todos los tramos (regresión con intercepto por tramo):
     cuánto cambia el parámetro por día.
  3. Se suma lo que aporta la dosis diaria que el usuario dice que usa (según la etiqueta del
     producto). Consumo = aporte de la dosis − cambio observado.
  4. Se convierte ese consumo a la dosis de mantenimiento del producto elegido.

Se asume que la dosis fue la misma durante la ventana. Sin IA.
"""
from __future__ import annotations

import math

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from backend.dosing import PRODUCTS
from backend.latest_values import value_of

DAY_S = 86400.0
PARAMS = {
    "kh": {"label": "KH (alcalinidad)", "unit": "dKH", "product": "aquaforest_kh_buffer", "decimals": 2},
    "calcium": {"label": "Calcio", "unit": "ppm", "product": "aquaforest_calcium", "decimals": 1},
    "magnesium": {"label": "Magnesio", "unit": "ppm", "product": "aquaforest_magnesium", "decimals": 1},
}
# 1 meq/L = 2.8 dKH = 20 ppm de calcio: el consumo de calcio "esperado" por cada dKH es ~7.1 ppm
CA_PER_DKH = 20.0 / 2.8
MIN_POINTS = 3
MIN_SPAN_DAYS = 3.0

# Valores que no pueden darse en un arrecife: casi siempre son errores al escribir (KH 80 en vez de 8.0)
VALID_RANGE = {"kh": (2.0, 20.0), "calcium": (200.0, 650.0), "magnesium": (800.0, 1900.0)}
# Consumo por día por encima del cual no se cree el cálculo (ni un SPS muy cargado llega ahí)
PLAUSIBLE_MAX = {"kh": 2.0, "calcium": 30.0, "magnesium": 15.0}
# Aumento máximo diario para productos que no están en el catálogo
DEFAULT_MAX_DAILY = {"kh": 0.5, "calcium": 20.0, "magnesium": 50.0}
# Aportes que la calculadora no puede medir
OTHER_SOURCES = {"kalkwasser", "calcium_reactor"}

DoseUnit = Literal["solution_ml", "dry_g", "custom_ml"]


class DoseIn(BaseModel):
    """Dosis diaria que usa hoy el acuarista para un parámetro."""
    amount: float = Field(0, ge=0, le=100000)
    unit: DoseUnit = "solution_ml"
    product: Optional[str] = None
    # Solo para unit="custom_ml": cuánto sube 1 ml del producto en 100 L (lo dice la etiqueta)
    rise_per_ml_100l: Optional[float] = Field(None, gt=0, le=1000)

    model_config = ConfigDict(extra="forbid")


class ConsumptionRequest(BaseModel):
    window_days: int = Field(21, ge=7, le=90)
    doses: Dict[Literal["kh", "calcium", "magnesium"], DoseIn] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def pooled_slope(points: List[tuple], cuts: List[datetime]) -> Optional[Dict[str, float]]:
    """
    points: [(datetime, valor)] ordenados. cuts: fechas de cambios de agua.
    Pendiente por día común a todos los tramos entre cortes. None si no alcanza.
    """
    if len(points) < MIN_POINTS:
        return None
    cuts = sorted(cuts)
    segments: List[List[tuple]] = [[]]
    ci = 0
    for ts, v in points:
        while ci < len(cuts) and ts >= cuts[ci]:
            ci += 1
            if segments[-1]:
                segments.append([])
        segments[-1].append((ts, v))

    t0 = points[0][0]
    sxx = sxy = 0.0
    used = 0
    span = 0.0
    residual_inputs = []
    for seg in segments:
        if len(seg) < 2:
            continue
        xs = [(ts - t0).total_seconds() / DAY_S for ts, _ in seg]
        ys = [v for _, v in seg]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        sxx += sum((x - mx) ** 2 for x in xs)
        sxy += sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        used += len(seg)
        span += xs[-1] - xs[0]
        residual_inputs.append((xs, ys, mx, my))
    if used < MIN_POINTS or span < MIN_SPAN_DAYS or sxx <= 1e-9:
        return None
    slope = sxy / sxx
    ss_res = sum((y - (my + slope * (x - mx))) ** 2
                 for xs, ys, mx, my in residual_inputs for x, y in zip(xs, ys))
    dof = max(1, used - len(residual_inputs) - 1)
    se = (ss_res / dof / sxx) ** 0.5
    return {"slope": slope, "se": se, "points": used, "span_days": span, "segments": len(residual_inputs)}


def dose_rise_per_day(param: str, dose: Optional[DoseIn], volume: float) -> Optional[float]:
    """Cuánto sube el parámetro por día la dosis indicada. None si el producto no corresponde."""
    if dose is None or dose.amount <= 0:
        return 0.0
    scale = 100.0 / volume
    if dose.unit == "custom_ml":
        if not dose.rise_per_ml_100l:
            return None
        return dose.amount * dose.rise_per_ml_100l * scale
    p = PRODUCTS.get(dose.product or PARAMS[param]["product"])
    if not p or p["parameter"] != param:
        return None
    if dose.unit == "dry_g":
        return dose.amount / 10.0 * p["rise_dry_per_10g_100l"] * scale
    return dose.amount / 100.0 * p["rise_solution_per_100ml_100l"] * scale


def _unit_rise(param: str, dose: Optional[DoseIn]) -> tuple:
    """(cuánto sube 1 unidad en 100 L, unidad, nombre del producto, receta, aumento máximo diario)."""
    if dose is not None and dose.unit == "custom_ml" and dose.rise_per_ml_100l:
        return dose.rise_per_ml_100l, "ml", None, None, DEFAULT_MAX_DAILY[param]
    key = (dose.product if dose and dose.product else None) or PARAMS[param]["product"]
    p = PRODUCTS.get(key)
    if not p or p["parameter"] != param:
        p = PRODUCTS[PARAMS[param]["product"]]
    if dose is not None and dose.unit == "dry_g":
        return p["rise_dry_per_10g_100l"] / 10.0, "g", p["name"], None, p["max_daily"]
    return (p["rise_solution_per_100ml_100l"] / 100.0, "ml", p["name"],
            f"{p['solution_g_per_l']:g} g por litro de agua RODI", p["max_daily"])


def _amount(rise_per_day: float, per_unit_100l: float, volume: float, unit: str) -> float:
    amount = max(0.0, rise_per_day) / per_unit_100l * (volume / 100.0)
    if unit == "g":
        return round(amount, 2)
    return round(amount, 1) if amount < 10 else float(round(amount))


def dose_plan(param: str, consumption: float, current_rise: float, volume: float,
              dose: Optional[DoseIn], noise: float) -> Dict[str, Any]:
    """
    Dosis que repone el consumo y cómo llegar a ella sin golpes: el primer paso nunca cubre más del
    75 % de la diferencia ni más de la mitad del aumento máximo diario de la etiqueta.
    """
    per_unit, unit, product, recipe, max_daily = _unit_rise(param, dose)
    diff = consumption - current_rise
    plan: Dict[str, Any] = {
        "unit": unit, "product": product, "recipe": recipe,
        "current_amount": _amount(current_rise, per_unit, volume, unit),
        "target_amount": _amount(consumption, per_unit, volume, unit),
    }
    if abs(diff) <= max(noise, 1e-9):
        plan.update({"keep": True, "start_amount": plan["current_amount"], "steps": 0})
        return plan
    step_cap = max_daily / 2.0
    first = min(abs(diff) * 0.75, step_cap)
    start_rise = current_rise + (first if diff > 0 else -first)
    plan.update({
        "keep": False,
        "start_amount": _amount(start_rise, per_unit, volume, unit),
        "steps": max(1, math.ceil(abs(diff) / step_cap - 1e-9)) + (1 if first < abs(diff) else 0),
        "direction": "subir" if diff > 0 else "bajar",
    })
    return plan


def compute_consumption(
    measurements: Iterable[Any],
    water_change_dates: Iterable[datetime],
    volume_liters: float,
    targets: Dict[str, dict],
    request: ConsumptionRequest,
    now: Optional[datetime] = None,
    dosing_method: Optional[str] = None,
) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=request.window_days)
    ms = [(_aware(getattr(m, "timestamp", None)), m) for m in measurements]
    ms = sorted([(ts, m) for ts, m in ms if ts is not None and since <= ts <= now], key=lambda t: t[0])
    cuts = [d for d in (_aware(x) for x in water_change_dates) if d is not None and since <= d <= now]
    other_source = dosing_method in OTHER_SOURCES

    results: Dict[str, Any] = {}
    for key, meta in PARAMS.items():
        if key not in targets:
            continue
        nd = meta["decimals"]
        lo_valid, hi_valid = VALID_RANGE[key]
        raw = [(ts, float(v)) for ts, m in ms if (v := value_of(m, key)) is not None]
        pts = [(ts, v) for ts, v in raw if lo_valid <= v <= hi_valid]
        dose = request.doses.get(key)
        row: Dict[str, Any] = {
            "parameter": key, "label": meta["label"], "unit": meta["unit"],
            "points": len(pts), "latest": pts[-1][1] if pts else None,
            "status": "sin_datos", "warnings": [], "dose_plan": None, "dose_blocked": [],
        }
        if len(raw) > len(pts):
            row["warnings"].append(
                f"Se descartaron {len(raw) - len(pts)} mediciones con valores imposibles "
                f"(fuera de {lo_valid:g}–{hi_valid:g} {meta['unit']}): revisa si hay un error al escribirlas."
            )
        fit = pooled_slope(pts, cuts)
        if fit is None:
            row["message"] = (
                f"Faltan mediciones: hacen falta al menos {MIN_POINTS} en {MIN_SPAN_DAYS:g} días o más "
                "sin un cambio de agua de por medio."
            )
            results[key] = row
            continue

        rise = dose_rise_per_day(key, dose, volume_liters)
        if rise is None:
            row["dose_blocked"].append("El producto elegido no corresponde a este parámetro.")
            rise = 0.0
        slope = fit["slope"]
        consumption = rise - slope
        noise = 2 * fit["se"]
        ref = max(abs(consumption), 1e-9)
        confidence = "alta" if fit["points"] >= 6 and fit["span_days"] >= 10 and noise < ref * 0.5 else (
            "media" if noise < ref else "baja")

        row.update({
            "observed_per_day": round(slope, nd + 1),
            "dose_per_day": round(rise, nd + 1),
            "consumption_per_day": round(consumption, nd + 1),
            "consumption_per_week": round(consumption * 7, nd),
            "uncertainty_per_day": round(noise, nd + 1),
            "span_days": round(fit["span_days"], 1),
            "segments": fit["segments"],
            "confidence": confidence,
        })

        # Una dosis de mantenimiento compensa el consumo, así que puede aportar más que el aumento máximo
        # diario de la etiqueta; pero si aporta más de lo que consume cualquier arrecife, el dato está mal.
        if rise > PLAUSIBLE_MAX[key]:
            row["dose_blocked"].append(
                f"La dosis que indicaste aporta {rise:.{nd}f} {meta['unit']} por día, más de lo que consume un "
                "arrecife real: revisa la dosis, la unidad y el volumen del acuario."
            )

        if consumption > PLAUSIBLE_MAX[key]:
            row["status"] = "revisar"
            row["message"] = (
                f"Sale un consumo de {consumption:.{nd}f} {meta['unit']} por día, más de lo que consume un arrecife "
                "real. Casi siempre es un error de medición, de volumen o de la dosis indicada: revisa los datos."
            )
        elif consumption > noise:
            row["status"] = "consume"
            row["message"] = f"El acuario consume unos {consumption:.{nd}f} {meta['unit']} por día."
        elif consumption < -noise:
            row["status"] = "sube"
            row["message"] = ("Sube más de lo que aporta la dosis que indicaste. Revisa la dosis, la sal de los "
                              "cambios de agua o el kit de prueba.")
        else:
            row["status"] = "estable"
            row["message"] = "El consumo es muy bajo o queda dentro del margen de error de las pruebas."

        if row["status"] == "consume":
            if confidence == "baja":
                row["dose_blocked"].append("Hay poca certeza en el cálculo: registra más mediciones antes de cambiar la dosis.")
            if other_source and key in ("kh", "calcium"):
                row["dose_blocked"].append(
                    "Tu acuario está configurado con kalkwasser o reactor de calcio: ese aporte no se puede "
                    "calcular aquí, así que no se sugiere una dosis."
                )
            if not row["dose_blocked"]:
                row["dose_plan"] = dose_plan(key, consumption, rise, volume_liters, dose, noise)

        # Cuándo sale del rango aceptable con lo que se hace hoy
        spec = targets.get(key) or {}
        lo = spec.get("ok_min", spec.get("min"))
        hi = spec.get("ok_max", spec.get("max"))
        latest = row["latest"]
        if latest is not None and abs(slope) > noise / 2:
            if slope < 0 and lo is not None and latest > lo:
                row["days_to_limit"] = int((latest - lo) / -slope)
                row["limit"] = lo
            elif slope > 0 and hi is not None and latest < hi:
                row["days_to_limit"] = int((hi - latest) / slope)
                row["limit"] = hi
        if fit["segments"] > 1:
            row["warnings"].append(f"Se separaron {fit['segments']} tramos por los cambios de agua.")
        results[key] = row

    # KH y calcio se consumen juntos (carbonato de calcio): ~7.1 ppm de calcio por cada dKH
    kh, ca = results.get("kh", {}), results.get("calcium", {})
    ratio_note = None
    if kh.get("status") == "consume" and ca.get("status") == "consume":
        ratio = ca["consumption_per_day"] / kh["consumption_per_day"]
        if not 4.0 <= ratio <= 11.0:
            ratio_note = (
                f"El calcio baja {ratio:.1f} ppm por cada dKH (lo normal es ~{CA_PER_DKH:.1f}). "
                "Puede ser error de un kit o una dosis que no es la que indicaste: repite las pruebas antes de cambiar la dosis."
            )
            for row in (kh, ca):
                row["dose_plan"] = None
                row["dose_blocked"].append("KH y calcio no cuadran entre sí: repite ambas pruebas.")

    return {
        "window_days": request.window_days,
        "volume_liters": volume_liters,
        "parameters": list(results.values()),
        "ratio_note": ratio_note,
        "assumption": "Se asume que usaste la misma dosis diaria durante todo el periodo analizado.",
    }
