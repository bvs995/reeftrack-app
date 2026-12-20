"""add_events_inhabitants_cycling

  * tank_events: bitácora del acuario (pez nuevo, dosificación, equipo, notas).
  * tank_inhabitants: habitantes del acuario.
  * tanks.cycling_started_at / cycling_completed_at: modo ciclado para acuarios nuevos.
  * sensor_devices.alert_state: cuándo se avisó por última vez de cada alerta del sensor.

En PostgreSQL las tablas nuevas quedan con RLS activado y sin permisos para anon/authenticated,
igual que el resto (ver 8a9b0c1d2e3f).

Revision ID: a0c1d2e3f4b5
Revises: 9b0c1d2e3f4a
Create Date: 2026-12-19 22:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'a0c1d2e3f4b5'
down_revision: Union[str, Sequence[str], None] = '9b0c1d2e3f4a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_TABLES = ("tank_events", "tank_inhabitants")
API_ROLES = ("anon", "authenticated")


def _columns(conn, table: str) -> set:
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def upgrade() -> None:
    conn = op.get_bind()
    tables = sa.inspect(conn).get_table_names()

    if "tank_events" not in tables:
        op.create_table(
            "tank_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tank_id", sa.Integer(), sa.ForeignKey("tanks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("category", sa.String(20), nullable=False, server_default="note"),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_tank_events_id", "tank_events", ["id"])
        op.create_index("ix_tank_events_tank_id", "tank_events", ["tank_id"])
        op.create_index("ix_tank_events_user_id", "tank_events", ["user_id"])
        op.create_index("ix_tank_events_occurred_at", "tank_events", ["occurred_at"])

    if "tank_inhabitants" not in tables:
        op.create_table(
            "tank_inhabitants",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("tank_id", sa.Integer(), sa.ForeignKey("tanks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(20), nullable=False, server_default="fish"),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("removed_reason", sa.String(20), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_tank_inhabitants_id", "tank_inhabitants", ["id"])
        op.create_index("ix_tank_inhabitants_tank_id", "tank_inhabitants", ["tank_id"])
        op.create_index("ix_tank_inhabitants_user_id", "tank_inhabitants", ["user_id"])

    tank_cols = _columns(conn, "tanks")
    if "cycling_started_at" not in tank_cols:
        op.add_column("tanks", sa.Column("cycling_started_at", sa.DateTime(timezone=True), nullable=True))
    if "cycling_completed_at" not in tank_cols:
        op.add_column("tanks", sa.Column("cycling_completed_at", sa.DateTime(timezone=True), nullable=True))

    if "alert_state" not in _columns(conn, "sensor_devices"):
        op.add_column("sensor_devices", sa.Column("alert_state", sa.Text(), nullable=True))

    if conn.dialect.name == "postgresql":
        for table in NEW_TABLES:
            op.execute(f'ALTER TABLE public."{table}" ENABLE ROW LEVEL SECURITY')
        roles = [r[0] for r in conn.execute(
            sa.text("SELECT rolname FROM pg_roles WHERE rolname = ANY(:names)"),
            {"names": list(API_ROLES)},
        )]
        if roles:
            who = ", ".join(roles)
            for table in NEW_TABLES:
                op.execute(f'REVOKE ALL ON public."{table}" FROM {who}')


def downgrade() -> None:
    conn = op.get_bind()
    tables = sa.inspect(conn).get_table_names()
    if "alert_state" in _columns(conn, "sensor_devices"):
        op.drop_column("sensor_devices", "alert_state")
    tank_cols = _columns(conn, "tanks")
    for col in ("cycling_completed_at", "cycling_started_at"):
        if col in tank_cols:
            op.drop_column("tanks", col)
    for table in ("tank_inhabitants", "tank_events"):
        if table in tables:
            op.drop_table(table)
