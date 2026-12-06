"""
Último valor registrado de cada parámetro de un acuario.

Los usuarios suelen registrar un parámetro a la vez (kits de gotas), así que la última medición
casi nunca trae todos los valores. Esta función recorre las mediciones de la más reciente a la
más antigua y toma, para cada parámetro, el primer valor que NO sea None. Un 0 (amoníaco o
nitrito en 0) es un valor válido. Si un parámetro nunca se midió queda en None: nunca se rellena
con la meta ideal del perfil.
"""
from typing import Any, Dict, Iterable, Optional

# parámetro -> columnas posibles en Measurement (nombres actuales y alias heredados)
PARAMETER_COLUMNS = {
    "salinity": ("salinity", "salinity_ppt"),
    "temperature": ("temperature", "temperatura"),
    "ph": ("ph",),
    "kh": ("kh", "alkalinity_dkh"),
    "calcium": ("calcium", "calcium_ppm", "calcio"),
    "magnesium": ("magnesium", "magnesium_ppm", "magnesio"),
    "nitrate": ("nitrate", "nitrate_ppm", "nitrato"),
    "phosphate": ("phosphate", "phosphate_ppm", "fosfato"),
    "ammonia": ("ammonia", "ammonia_ppm"),
    "nitrite": ("nitrite", "nitrite_ppm"),
    "gh": ("gh_dgh",),
}


def first_not_none(*values: Any) -> Any:
    for v in values:
        if v is not None:
            return v
    return None


def value_of(measurement: Any, parameter: str) -> Optional[float]:
    return first_not_none(*(getattr(measurement, col, None) for col in PARAMETER_COLUMNS[parameter]))


def latest_parameter_values(measurements_newest_first: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
    """{parametro: {"value": float|None, "measured_at": datetime|None}} para todos los parámetros."""
    out = {p: {"value": None, "measured_at": None} for p in PARAMETER_COLUMNS}
    pending = set(PARAMETER_COLUMNS)
    for m in measurements_newest_first:
        for p in list(pending):
            v = value_of(m, p)
            if v is not None:
                out[p] = {"value": v, "measured_at": getattr(m, "timestamp", None)}
                pending.discard(p)
        if not pending:
            break
    return out
