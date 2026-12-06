"""
AquaReef - Calculadora de dosis según la etiqueta del producto (solo administrador).

Sin IA: aplica la fórmula que imprime el fabricante y respeta su aumento máximo diario.
Los datos salen de las etiquetas de Aquaforest (KH Buffer, Calcium, Magnesium).
"""
import math
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

# rise_dry: cuánto sube el parámetro 10 g de producto en 100 L.
# solution_g_per_l / rise_solution: solución que recomienda la etiqueta y cuánto suben 100 ml de
# esa solución en 100 L. max_daily: aumento máximo por día. recommended: rango de la etiqueta.
PRODUCTS: Dict[str, dict] = {
    "aquaforest_kh_buffer": {
        "name": "Aquaforest KH Buffer",
        "parameter": "kh",
        "unit": "dKH",
        "rise_dry_per_10g_100l": 3.3,
        "solution_g_per_l": 80.0,
        "rise_solution_per_100ml_100l": 2.6,
        "max_daily": 0.5,
        "recommended": [6.5, 8.5],
        "bounds": [0.0, 20.0],
        "notes": "No lo agregues junto con el calcio: sepáralos al menos una hora y en zonas distintas.",
    },
    "aquaforest_calcium": {
        "name": "Aquaforest Calcium",
        "parameter": "calcium",
        "unit": "ppm",
        "rise_dry_per_10g_100l": 36.0,
        "solution_g_per_l": 50.0,
        "rise_solution_per_100ml_100l": 18.0,
        "max_daily": 20.0,
        "recommended": [380.0, 460.0],
        "bounds": [0.0, 700.0],
        "notes": "No lo agregues junto con el KH Buffer. Se puede combinar con magnesio.",
    },
    "aquaforest_magnesium": {
        "name": "Aquaforest Magnesium",
        "parameter": "magnesium",
        "unit": "ppm",
        "rise_dry_per_10g_100l": 12.0,
        "solution_g_per_l": 10.0,
        "rise_solution_per_100ml_100l": 1.2,
        "max_daily": 50.0,
        "recommended": [1180.0, 1460.0],
        "bounds": [0.0, 2000.0],
        "notes": "Para subidas grandes conviene disolver el polvo en RODI: la solución de la etiqueta es muy diluida.",
    },
}

ProductKey = Literal["aquaforest_kh_buffer", "aquaforest_calcium", "aquaforest_magnesium"]


class DosingRequest(BaseModel):
    product: ProductKey
    volume_liters: float = Field(..., gt=0, le=5000, description="Volumen neto de agua del sistema")
    current_value: float = Field(..., ge=0)
    target_value: float = Field(..., ge=0)

    model_config = ConfigDict(extra="forbid")


class DosingResult(BaseModel):
    product: str
    product_name: str
    unit: str
    volume_liters: float
    current_value: float
    target_value: float
    total_increase: float
    days: int
    increase_per_day: float
    dry_grams_per_day: float
    solution_ml_per_day: float
    dry_grams_total: float
    solution_ml_total: float
    solution_recipe: str
    max_daily: float
    recommended_range: List[float]
    warnings: List[str]
    notes: str


def _r(x: float, nd: int = 2) -> float:
    return round(x + 0.0, nd)


def calculate_dose(req: DosingRequest) -> DosingResult:
    p = PRODUCTS[req.product]
    lo, hi = p["bounds"]
    warnings: List[str] = []
    for label, v in (("actual", req.current_value), ("meta", req.target_value)):
        if not (lo <= v <= hi):
            raise ValueError(f"El valor {label} ({v} {p['unit']}) está fuera de lo posible para este parámetro ({lo}-{hi}).")

    rec_lo, rec_hi = p["recommended"]
    if not (rec_lo <= req.target_value <= rec_hi):
        warnings.append(f"La meta está fuera del rango de la etiqueta ({rec_lo}-{rec_hi} {p['unit']}).")

    delta = req.target_value - req.current_value
    scale = req.volume_liters / 100.0
    if delta <= 0:
        warnings.append("El valor actual ya está en la meta o por encima: no hace falta dosificar. Este producto solo sube el parámetro.")
        days, per_day, dry_day, sol_day = 0, 0.0, 0.0, 0.0
    else:
        days = max(1, math.ceil(delta / p["max_daily"] - 1e-9))
        per_day = delta / days
        dry_day = per_day * 10.0 / p["rise_dry_per_10g_100l"] * scale
        sol_day = per_day * 100.0 / p["rise_solution_per_100ml_100l"] * scale
        if days > 1:
            warnings.append(f"Para no superar {p['max_daily']} {p['unit']} por día se reparte en {days} días. Mide antes de cada dosis.")

    return DosingResult(
        product=req.product,
        product_name=p["name"],
        unit=p["unit"],
        volume_liters=req.volume_liters,
        current_value=req.current_value,
        target_value=req.target_value,
        total_increase=_r(max(delta, 0.0)),
        days=days,
        increase_per_day=_r(per_day),
        dry_grams_per_day=_r(dry_day),
        solution_ml_per_day=_r(sol_day, 0),
        dry_grams_total=_r(dry_day * days),
        solution_ml_total=_r(sol_day * days, 0),
        solution_recipe=f"{p['solution_g_per_l']:g} g de producto en 1000 ml de agua RODI",
        max_daily=p["max_daily"],
        recommended_range=[rec_lo, rec_hi],
        warnings=warnings,
        notes=p["notes"],
    )


def list_products() -> List[dict]:
    return [
        {"key": k, "name": v["name"], "parameter": v["parameter"], "unit": v["unit"],
         "max_daily": v["max_daily"], "recommended": v["recommended"]}
        for k, v in PRODUCTS.items()
    ]
