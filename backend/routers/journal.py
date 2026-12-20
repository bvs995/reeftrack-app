"""
AquaReef - Bitácora del acuario, habitantes y modo ciclado.

Todo queda limitado al acuario del usuario autenticado (404 si no es suyo).
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.consents import (
    DOSING_KIND, DOSING_POINTS, DOSING_TITLE, DOSING_VERSION, dosing_text_sha256,
)
from backend.consumption import ConsumptionRequest, compute_consumption
from backend.cycling import cycle_status
from backend.dosing import list_products
from backend.marine_profiles import get_marine_profile
from backend.database import get_db
from backend.models import (
    Measurement,
    Tank,
    TankEvent,
    TankEventCreate,
    TankEventResponse,
    TankInhabitant,
    TankInhabitantCreate,
    TankInhabitantRemove,
    TankInhabitantResponse,
    User,
    UserConsent,
    WaterChange,
)

router = APIRouter(tags=["Bitácora y habitantes"])

MAX_EVENTS_PER_TANK = 3000
MAX_INHABITANTS_PER_TANK = 500

KIND_LABELS = {"fish": "pez", "coral": "coral", "invertebrate": "invertebrado", "plant": "planta", "other": "habitante"}
REMOVAL_LABELS = {"died": "Murió", "rehomed": "Salió del acuario", "other": "Retirado"}


def _owned_tank(db: Session, tank_id: int, user: User) -> Tank:
    tank = db.query(Tank).filter(Tank.id == tank_id, Tank.user_id == user.id).first()
    if not tank:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Acuario no encontrado.")
    return tank


def _when(value: Optional[datetime], field: str) -> datetime:
    """Fecha del evento en UTC: no más de 1 día en el futuro ni más de 15 años atrás."""
    now = datetime.now(timezone.utc)
    if value is None:
        return now
    v = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    v = v.astimezone(timezone.utc)
    if v > now + timedelta(days=1) or v < now - timedelta(days=365 * 15):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Fecha de {field} fuera de rango.")
    return v


# ------------------------------------------------------------------ bitácora

@router.get("/api/tanks/{tank_id}/events", response_model=List[TankEventResponse], summary="Bitácora del acuario")
def list_events(
    tank_id: int,
    days: int = Query(90, ge=1, le=3650),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, tank_id, current_user)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    return (
        db.query(TankEvent)
        .filter(TankEvent.tank_id == tank_id, TankEvent.user_id == current_user.id, TankEvent.occurred_at >= since)
        .order_by(TankEvent.occurred_at.desc())
        .limit(300)
        .all()
    )


@router.post("/api/tanks/{tank_id}/events", response_model=TankEventResponse, status_code=status.HTTP_201_CREATED,
             summary="Agregar una entrada a la bitácora")
def create_event(
    tank_id: int,
    payload: TankEventCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, tank_id, current_user)
    count = db.query(TankEvent).filter(TankEvent.tank_id == tank_id).count()
    if count >= MAX_EVENTS_PER_TANK:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La bitácora de este acuario está llena.")
    ev = TankEvent(
        tank_id=tank_id,
        user_id=current_user.id,
        occurred_at=_when(payload.occurred_at, "la entrada"),
        category=payload.category,
        title=payload.title.strip(),
        notes=(payload.notes or "").strip() or None,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


@router.delete("/api/tanks/{tank_id}/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Borrar una entrada de la bitácora")
def delete_event(
    tank_id: int,
    event_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, tank_id, current_user)
    ev = db.query(TankEvent).filter(
        TankEvent.id == event_id, TankEvent.tank_id == tank_id, TankEvent.user_id == current_user.id
    ).first()
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entrada no encontrada.")
    db.delete(ev)
    db.commit()


# ------------------------------------------------------------------ habitantes

@router.get("/api/tanks/{tank_id}/inhabitants", response_model=List[TankInhabitantResponse],
            summary="Habitantes del acuario")
def list_inhabitants(
    tank_id: int,
    include_removed: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, tank_id, current_user)
    q = db.query(TankInhabitant).filter(TankInhabitant.tank_id == tank_id, TankInhabitant.user_id == current_user.id)
    if not include_removed:
        q = q.filter(TankInhabitant.removed_at.is_(None))
    return q.order_by(TankInhabitant.added_at.desc()).all()


@router.post("/api/tanks/{tank_id}/inhabitants", response_model=TankInhabitantResponse,
             status_code=status.HTTP_201_CREATED, summary="Agregar un habitante (también queda en la bitácora)")
def add_inhabitant(
    tank_id: int,
    payload: TankInhabitantCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, tank_id, current_user)
    if db.query(TankInhabitant).filter(TankInhabitant.tank_id == tank_id).count() >= MAX_INHABITANTS_PER_TANK:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Demasiados habitantes registrados en este acuario.")
    added = _when(payload.added_at, "ingreso")
    name = payload.name.strip()
    inh = TankInhabitant(
        tank_id=tank_id, user_id=current_user.id, kind=payload.kind, name=name,
        quantity=payload.quantity, added_at=added, notes=(payload.notes or "").strip() or None,
    )
    db.add(inh)
    qty = f"{payload.quantity} × " if payload.quantity > 1 else ""
    db.add(TankEvent(
        tank_id=tank_id, user_id=current_user.id, occurred_at=added, category="livestock",
        title=f"Nuevo {KIND_LABELS.get(payload.kind, 'habitante')}: {qty}{name}"[:120],
    ))
    db.commit()
    db.refresh(inh)
    return inh


@router.post("/api/tanks/{tank_id}/inhabitants/{inhabitant_id}/remove", response_model=TankInhabitantResponse,
             summary="Marcar que un habitante murió o salió del acuario (queda en la bitácora)")
def remove_inhabitant(
    tank_id: int,
    inhabitant_id: int,
    payload: TankInhabitantRemove,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, tank_id, current_user)
    inh = db.query(TankInhabitant).filter(
        TankInhabitant.id == inhabitant_id, TankInhabitant.tank_id == tank_id,
        TankInhabitant.user_id == current_user.id,
    ).first()
    if not inh:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Habitante no encontrado.")
    if inh.removed_at is not None:
        return inh
    when = _when(payload.removed_at, "salida")
    inh.removed_at = when
    inh.removed_reason = payload.reason
    db.add(TankEvent(
        tank_id=tank_id, user_id=current_user.id, occurred_at=when, category="livestock",
        title=f"{REMOVAL_LABELS.get(payload.reason, 'Retirado')}: {inh.name}"[:120],
    ))
    db.commit()
    db.refresh(inh)
    return inh


@router.delete("/api/tanks/{tank_id}/inhabitants/{inhabitant_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Borrar un habitante registrado por error")
def delete_inhabitant(
    tank_id: int,
    inhabitant_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_tank(db, tank_id, current_user)
    inh = db.query(TankInhabitant).filter(
        TankInhabitant.id == inhabitant_id, TankInhabitant.tank_id == tank_id,
        TankInhabitant.user_id == current_user.id,
    ).first()
    if not inh:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Habitante no encontrado.")
    db.delete(inh)
    db.commit()


# ------------------------------------------------------------------ modo ciclado

def _cycling_payload(db: Session, tank: Tank, user: User) -> dict:
    ms = db.query(Measurement).filter(
        Measurement.tank_id == tank.id, Measurement.user_id == user.id
    ).order_by(Measurement.timestamp.asc()).all()
    status_ = cycle_status(tank, ms)
    completed = tank.cycling_completed_at
    return {
        "active": status_ is not None,
        "completed_at": completed.isoformat() if completed else None,
        "status": status_,
    }


@router.get("/api/tanks/{tank_id}/cycling", summary="Estado del modo ciclado")
def get_cycling(tank_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tank = _owned_tank(db, tank_id, current_user)
    return _cycling_payload(db, tank, current_user)


@router.post("/api/tanks/{tank_id}/cycling/start", summary="Activar el modo ciclado (acuario nuevo)")
def start_cycling(tank_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tank = _owned_tank(db, tank_id, current_user)
    now = datetime.now(timezone.utc)
    tank.cycling_started_at = now
    tank.cycling_completed_at = None
    db.add(TankEvent(tank_id=tank.id, user_id=current_user.id, occurred_at=now, category="note",
                     title="Inicio del ciclado"))
    db.commit()
    return _cycling_payload(db, tank, current_user)


@router.post("/api/tanks/{tank_id}/cycling/complete", summary="Dar el ciclo por completo")
def complete_cycling(tank_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tank = _owned_tank(db, tank_id, current_user)
    if tank.cycling_started_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El modo ciclado no está activo.")
    now = datetime.now(timezone.utc)
    tank.cycling_completed_at = now
    db.add(TankEvent(tank_id=tank.id, user_id=current_user.id, occurred_at=now, category="note",
                     title="Ciclo completo"))
    db.commit()
    return _cycling_payload(db, tank, current_user)


@router.delete("/api/tanks/{tank_id}/cycling", summary="Desactivar el modo ciclado")
def cancel_cycling(tank_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tank = _owned_tank(db, tank_id, current_user)
    tank.cycling_started_at = None
    tank.cycling_completed_at = None
    db.commit()
    return _cycling_payload(db, tank, current_user)


# ------------------------------------------------------------------ consumo diario

@router.get("/api/dosing/products", summary="Productos con datos de etiqueta para la calculadora de consumo")
def dosing_products(current_user: User = Depends(get_current_user)):
    return list_products()


def _dosing_consent(db: Session, user: User) -> Optional[UserConsent]:
    return (
        db.query(UserConsent)
        .filter(UserConsent.user_id == user.id, UserConsent.kind == DOSING_KIND,
                UserConsent.version == DOSING_VERSION, UserConsent.text_sha256 == dosing_text_sha256())
        .order_by(UserConsent.accepted_at.desc())
        .first()
    )


@router.get("/api/dosing/consent", summary="Aviso de la calculadora de consumo y si el usuario ya lo aceptó")
def get_dosing_consent(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = _dosing_consent(db, current_user)
    return {
        "version": DOSING_VERSION,
        "title": DOSING_TITLE,
        "points": DOSING_POINTS,
        "accepted": c is not None,
        "accepted_at": c.accepted_at.isoformat() if c else None,
    }


class DosingConsentIn(BaseModel):
    version: str = Field(..., max_length=20)
    model_config = ConfigDict(extra="forbid")


@router.post("/api/dosing/consent", status_code=status.HTTP_201_CREATED,
             summary="Registrar que el usuario aceptó el aviso de la calculadora")
def accept_dosing_consent(
    payload: DosingConsentIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Solo se acepta la versión vigente: si el texto cambió mientras estaba abierto, debe leerlo de nuevo
    if payload.version != DOSING_VERSION:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="El aviso cambió: vuelve a leerlo antes de aceptarlo.")
    existing = _dosing_consent(db, current_user)
    if existing is None:
        existing = UserConsent(user_id=current_user.id, kind=DOSING_KIND, version=DOSING_VERSION,
                               text_sha256=dosing_text_sha256())
        db.add(existing)
        db.commit()
        db.refresh(existing)
    return {"version": DOSING_VERSION, "accepted": True, "accepted_at": existing.accepted_at.isoformat()}


@router.post("/api/tanks/{tank_id}/consumption", summary="Consumo diario de KH, calcio y magnesio")
def tank_consumption(
    tank_id: int,
    payload: ConsumptionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tank = _owned_tank(db, tank_id, current_user)
    if _dosing_consent(db, current_user) is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Acepta el aviso de la calculadora antes de usarla.")
    profile = get_marine_profile(tank.reef_profile or tank.tank_type)
    targets = {k: v for k, v in (profile.get("targets") or {}).items() if k in ("kh", "calcium", "magnesium")}
    if "calcium" not in targets:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="La calculadora de consumo es para acuarios de arrecife (corales).")
    since = datetime.now(timezone.utc) - timedelta(days=payload.window_days + 1)
    ms = db.query(Measurement).filter(
        Measurement.tank_id == tank.id, Measurement.user_id == current_user.id, Measurement.timestamp >= since
    ).all()
    wcs = [w.performed_at for w in db.query(WaterChange).filter(
        WaterChange.tank_id == tank.id, WaterChange.performed_at >= since
    ).all()]
    volume = float(tank.volume_liters or 0)
    if volume < 10:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Configura el volumen neto de agua de tu acuario antes de usar la calculadora.")
    result = compute_consumption(ms, wcs, volume, targets, payload, dosing_method=tank.dosing_method)
    result["dosing_method"] = tank.dosing_method
    return result
