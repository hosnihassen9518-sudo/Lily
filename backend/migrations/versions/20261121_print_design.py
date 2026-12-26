"""Attach a printable design and photograph to a product."""

from alembic import op
import sqlalchemy as sa

revision = "20261121_print_design"
down_revision = "20261120_firmware_programs"
branch_labels = None
depends_on = None


def upgrade():
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("device_models")}
    for name, kind in (
        ("print_design_filename", sa.String(120)),
        ("print_design_stl", sa.LargeBinary()),
        ("print_design_image", sa.LargeBinary()),
    ):
        if name not in existing:
            op.add_column("device_models", sa.Column(name, kind, nullable=True))


def downgrade():
    with op.batch_alter_table("device_models") as batch:
        for name in ("print_design_image", "print_design_stl", "print_design_filename"):
            batch.drop_column(name)
