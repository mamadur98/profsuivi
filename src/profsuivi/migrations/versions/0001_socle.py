"""Lot 1 : socle (années scolaires, réglages)

Révision : 0001
Précédente :
"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "annee_scolaire",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("libelle", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("archivee", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "reglage",
        sa.Column("cle", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("valeur", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.PrimaryKeyConstraint("cle"),
    )


def downgrade() -> None:
    op.drop_table("reglage")
    op.drop_table("annee_scolaire")
