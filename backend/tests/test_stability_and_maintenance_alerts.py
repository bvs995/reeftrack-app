"""Matriz de estabilidad biológica, avisos de mantenimiento y recordatorios push."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from backend import push_service
from backend.maintenance_service import maintenance_due_alerts
from backend.marine_profiles import get_marine_profile
from backend.stability import compute_stability

NOW = datetime(2026, 12, 20, 0, 30, tzinfo=timezone.utc)


def _m(days_ago, **vals):
    return SimpleNamespace(timestamp=NOW - timedelta(days=days_ago), **vals)


def _fowlr():
    p = get_marine_profile("fish_only")
    return p["targets"], p["visible_fields"]


def test_no_measurements_gives_no_score():
    t, v = _fowlr()
    r = compute_stability([], t, v, now=NOW)
    assert r["score"] is None and r["label"] == "Sin datos"


def test_all_on_target_is_stable():
    t, v = _fowlr()
    vals = {k: t[k].get("target", (t[k]["min"] + t[k]["max"]) / 2) for k in t if v.get(k)}
    attrs = {"gh_dgh" if k == "gh_dgh" else k: x for k, x in vals.items()}
    r = compute_stability([_m(1, **attrs)], t, v, now=NOW)
    assert r["score"] >= 95
    assert r["label"] == "Estable"
    assert r["confidence"] == "alta"


def test_high_nitrate_lowers_score_and_changes_with_data():
    t, v = _fowlr()
    good = [_m(1, salinity=1.024, temperature=25.0, ph=8.2, kh=8.0, nitrate=10, phosphate=0.05, ammonia=0, nitrite=0)]
    bad = [_m(1, salinity=1.024, temperature=25.0, ph=8.2, kh=8.0, nitrate=80, phosphate=0.05, ammonia=0, nitrite=0)]
    s_good = compute_stability(good, t, v, now=NOW)["score"]
    s_bad = compute_stability(bad, t, v, now=NOW)["score"]
    assert s_good > s_bad
    row = next(r for r in compute_stability(bad, t, v, now=NOW)["rows"] if r["parameter"] == "nitrate")
    assert row["status"] == "fuera" and row["score"] <= 15  # 80 ppm, el doble del aceptable (40) en FOWLR


def test_ammonia_out_of_range_caps_score():
    t, v = _fowlr()
    ms = [_m(1, salinity=1.024, temperature=25.0, ph=8.2, kh=8.0, nitrate=5, phosphate=0.05, ammonia=1.0, nitrite=0)]
    r = compute_stability(ms, t, v, now=NOW)
    assert r["score"] <= 40
    assert r["caps"]


def test_reading_outside_only_by_kit_margin_is_at_limit():
    t, v = _fowlr()
    hi = t["kh"]["max"]
    r = compute_stability([_m(1, kh=hi + 0.2)], t, v, now=NOW)  # margen KH ±0.3
    row = next(x for x in r["rows"] if x["parameter"] == "kh")
    assert row["status"] == "en_margen" and row["range_score"] == 85


def test_old_readings_are_ignored():
    t, v = _fowlr()
    r = compute_stability([_m(45, nitrate=200)], t, v, now=NOW)
    assert r["score"] is None
    assert next(x for x in r["rows"] if x["parameter"] == "nitrate")["status"] == "desactualizado"


def _task(tid, due_in_days, enabled=True, title="Limpiar vidrios"):
    return SimpleNamespace(id=tid, title=title, is_enabled=enabled, frequency_days=7,
                           last_completed_at=NOW - timedelta(days=7 - due_in_days),
                           next_due_at=NOW + timedelta(days=due_in_days))


def test_maintenance_alerts_only_due_or_overdue():
    alerts = maintenance_due_alerts([_task(1, -2), _task(2, 0.5), _task(3, 5), _task(4, -1, enabled=False)], now=NOW)
    ids = [a["id"].split("-")[1] for a in alerts]
    assert ids == ["1", "2"]
    assert alerts[0]["type"] == "danger" and "Venció hace 2 días" in alerts[0]["message"]
    assert alerts[1]["type"] == "warning" and alerts[1]["kind"] == "maintenance"


def test_push_reminders_send_for_due_tasks(monkeypatch):
    sent = []
    monkeypatch.setattr(push_service, "send_push_to_user", lambda **kw: sent.append(kw) or 1)

    class Q:
        def __init__(self, rows):
            self.rows = rows
        def filter(self, *a, **k):
            return self
        def all(self):
            return self.rows

    class DB:
        def query(self, model):
            if model is push_service.PushSubscription:
                return Q([SimpleNamespace(user_id=7)])
            return Q([_task(1, -1), _task(2, 3)])

    out = push_service.process_daily_maintenance_reminders(DB())
    assert out["sent_notifications"] == 1
    assert "vencidas" in sent[0]["body"]
