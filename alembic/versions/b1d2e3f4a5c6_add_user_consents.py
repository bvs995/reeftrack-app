"""add_user_consents

Constancia de avisos aceptados por el usuario (p. ej. el de la calculadora de consumo): tipo,
versión, hash del texto y fecha. Solo se agregan filas.

En PostgreSQL queda con RLS activado y sin permisos para anon/authenticated (ver 8a9b0c1d2e3f).

Revision ID: b1d2e3f4a5c6
Revises: a0c1d2e3f4b5
Create Date: 2026-12-19 23:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'b1d2e3f4a5c6'
down_revision: Union[str, Sequence[str], None] = 'a0c1d2e3f4b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

API_ROLES = ("anon", "authenticated")


def upgrade() -> None:
    conn = op.get_bind()
    if "user_consents" not in sa.inspect(conn).get_table_names():
        op.create_table(
            "user_consents",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(40), nullable=False),
            sa.Column("version", sa.String(20), nullable=False),
            sa.Column("text_sha256", sa.String(64), nullable=False),
            sa.Column("accepted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_user_consents_id", "user_consents", ["id"])
        op.create_index("ix_user_consents_user_id", "user_consents", ["user_id"])

    if conn.dialect.name == "postgresql":
        op.execute('ALTER TABLE public."user_consents" ENABLE ROW LEVEL SECURITY')
        roles = [r[0] for r in conn.execute(
            sa.text("SELECT rolname FROM pg_roles WHERE rolname = ANY(:names)"),
            {"names": list(API_ROLES)},
        )]
        if roles:
            op.execute(f'REVOKE ALL ON public."user_consents" FROM {", ".join(roles)}')


def downgrade() -> None:
    if "user_consents" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("user_consents")
