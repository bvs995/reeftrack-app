"""
AquaReef - Amoníaco libre (NH3) a partir del amoníaco total.

Los kits miden amoníaco total (NH3 + NH4+). Lo tóxico es el NH3 libre, y su proporción depende del pH y
de la temperatura: a pH 8.2 y 25 °C es ~8 %, a pH 7.0 es ~0.6 %. Por eso 0.25 ppm de total puede ser
inofensivo en un acuario plantado ácido y peligroso en uno marino.

Fórmula de Emerson et al. (1975): pKa = 0.09018 + 2729.92 / T(K); fracción = 1 / (1 + 10^(pKa - pH)).
En agua de mar el pKa sube ~0.1 (fuerza iónica a ~35 ppt), así que la fracción libre es algo menor.
"""
from typing import Optional

MARINE_PKA_SHIFT = 0.10


def free_ammonia_fraction(ph: float, temp_c: float, marine: bool = False) -> float:
    pka = 0.09018 + 2729.92 / (temp_c + 273.15)
    if marine:
        pka += MARINE_PKA_SHIFT
    return 1.0 / (1.0 + 10 ** (pka - ph))


def free_ammonia(
    total_ppm: Optional[float],
    ph: Optional[float],
    temp_c: Optional[float],
    marine: bool = False,
) -> Optional[float]:
    """NH3 libre en ppm, o None si falta el total, el pH o la temperatura (o son valores imposibles)."""
    if total_ppm is None or ph is None or temp_c is None:
        return None
    try:
        total, ph_f, t = float(total_ppm), float(ph), float(temp_c)
    except (TypeError, ValueError):
        return None
    if total < 0 or not (4.0 <= ph_f <= 10.5) or not (0.0 <= t <= 40.0):
        return None
    return total * free_ammonia_fraction(ph_f, t, marine)
