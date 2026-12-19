"""add_sensor_devices_and_readings

Tablas para los sensores AquaReef (ESP32):
  * sensor_devices: un dispositivo por acuario, con el hash SHA-256 de su token.
  * sensor_readings: lecturas automáticas (temperatura, pH, nivel), separadas de
    `measurements` para no mezclarlas con las pruebas manuales.

En PostgreSQL ambas quedan con RLS activado y sin permisos para anon/authenticated,
igual que el resto de tablas (ver 8a9b0c1d2e3f).

Revision ID: 9b0c1d2e3f4a
Revises: 8a9b0c1d2e3f
Create Date: 2026-12-18 21:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '9b0c1d2e3f4a'
down_revision: Union[str, Sequence[str], None] = '8a9b0c1d2e3f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_TABLES = ("sensor_devices", "sensor_readings")
API_ROLES = ("anon", "authenticated")


def upgrade() -> None:
    conn = op.get_bind()
    tables = sa.inspect(conn).get_table_names()

    if "sensor_devices" not in tables:
        op.create_table(
            "sensor_devices",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tank_id", sa.Integer(), sa.ForeignKey("tanks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False),
            sa.Column("token_prefix", sa.String(16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_sensor_devices_id", "sensor_devices", ["id"])
        op.create_index("ix_sensor_devices_user_id", "sensor_devices", ["user_id"])
        op.create_index("ix_sensor_devices_tank_id", "sensor_devices", ["tank_id"])
        op.create_index("ix_sensor_devices_token_hash", "sensor_devices", ["token_hash"], unique=True)

    if "sensor_readings" not in tables:
        op.create_table(
            "sensor_readings",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("device_id", sa.Integer(), sa.ForeignKey("sensor_devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tank_id", sa.Integer(), sa.ForeignKey("tanks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("temperature", sa.Float(), nullable=True),
            sa.Column("ph", sa.Float(), nullable=True),
            sa.Column("ph_calibrated", sa.Boolean(), nullable=True),
            sa.Column("level_cm", sa.Float(), nullable=True),
        )
        op.create_index("ix_sensor_readings_id", "sensor_readings", ["id"])
        op.create_index("ix_sensor_readings_device_id", "sensor_readings", ["device_id"])
        op.create_index("ix_sensor_readings_tank_id", "sensor_readings", ["tank_id"])
        op.create_index("ix_sensor_readings_user_id", "sensor_readings", ["user_id"])
        op.create_index("ix_sensor_readings_recorded_at", "sensor_readings", ["recorded_at"])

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
    tables = sa.inspect(op.get_bind()).get_table_names()
    if "sensor_readings" in tables:
        op.drop_table("sensor_readings")
    if "sensor_devices" in tables:
        op.drop_table("sensor_devices")
