"""Diagnóstico: un hallazgo por parámetro, textos en español y salinidad en densidad (SG)."""
from backend.ai_validator import AIDiagnosisOutput, DiagnosticFinding
from backend.uncertainty import calculate_measurement_uncertainty, evaluate_parameter_with_interval


def _f(param, obs, conf=0.65, status="probable"):
    return DiagnosticFinding(parameter=param, observation=obs, confidence=conf, status=status)


def test_duplicate_findings_are_merged():
    out = AIDiagnosisOutput(
        severity="critical", overall_confidence=0.85, summary="x",
        findings=[
            _f("salinity", "Lectura A."),
            _f("salinity_ppt", "Lectura A."),
            _f("nitrate", "Nitrato alto.", 0.9, "confirmed"),
            _f("salinity", "Dato extra."),
        ],
    )
    params = [f.parameter for f in out.findings]
    assert params == ["salinity", "nitrate"]
    assert out.findings[0].observation == "Lectura A. Además: Dato extra."


def test_merge_keeps_most_severe():
    out = AIDiagnosisOutput(
        severity="critical", overall_confidence=0.85, summary="x",
        findings=[_f("nitrate", "Probable.", 0.6, "probable"), _f("no3", "Confirmado.", 0.9, "confirmed")],
    )
    assert len(out.findings) == 1
    assert out.findings[0].observation.startswith("Confirmado.")
    assert out.findings[0].status == "confirmed"


def test_alert_text_is_spanish():
    out = AIDiagnosisOutput(
        severity="critical", overall_confidence=0.85, summary="x",
        findings=[_f("nitrate", "Alto.", 0.9, "confirmed")],
    )
    assert out.alerta_predictiva == "Alerta crítica: requiere atención en nitrato (NO₃)."
    assert "CRITICAL" not in out.alerta_predictiva


def test_salinity_sg_uses_refractometer_error():
    u = calculate_measurement_uncertainty("salinity", 1.024)
    assert u.error == 0.001
    assert (u.min_val, u.max_val) == (1.023, 1.025)
    # 1.024 ± 0.001 con máximo 1.025 queda dentro del rango: ya no es falsa alarma
    r = evaluate_parameter_with_interval("salinity", u, safe_min=1.023, safe_max=1.025, profile_name="FOWLR")
    assert not r.is_alert


def test_salinity_ppt_keeps_ppt_error():
    assert calculate_measurement_uncertainty("salinity", 35.0).error == 1.0


def test_messages_use_spanish_names():
    u = calculate_measurement_uncertainty("nitrate", 80.0)
    r = evaluate_parameter_with_interval("nitrate", u, safe_min=None, safe_max=30.0, profile_name="Solo Peces")
    assert "nitrato (NO₃)" in r.message
    assert "NITRATE" not in r.message and "NITRATE" not in r.title
