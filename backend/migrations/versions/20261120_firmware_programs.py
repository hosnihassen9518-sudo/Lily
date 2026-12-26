"""Add reusable firmware programs to the product catalog."""

from alembic import op
import sqlalchemy as sa

revision = '20261120_firmware_programs'
down_revision = '20261113_catalog_usb'
branch_labels = None
depends_on = None


def upgrade():
    inspect = sa.inspect(op.get_bind())
    if not inspect.has_table('firmware_programs'):
        op.create_table(
            'firmware_programs',
            sa.Column('key', sa.String(80), primary_key=True),
            sa.Column('name', sa.String(80), nullable=False),
            sa.Column('description', sa.String(500), nullable=False),
            sa.Column('profile', sa.String(80), nullable=False),
            sa.Column('variables', sa.JSON(), nullable=False),
            sa.Column('source_files', sa.JSON(), nullable=False),
            sa.Column('archive', sa.LargeBinary(), nullable=True),
            sa.Column('revision', sa.Integer(), nullable=False),
        )
    if 'firmware_program_key' not in {c['name'] for c in inspect.get_columns('device_models')}:
        with op.batch_alter_table('device_models') as batch:
            batch.add_column(sa.Column('firmware_program_key', sa.String(80), nullable=True))
            batch.create_foreign_key('fk_device_models_firmware_program', 'firmware_programs',
                                     ['firmware_program_key'], ['key'])
            batch.create_index('ix_device_models_firmware_program_key', ['firmware_program_key'])

    bind = op.get_bind()
    programs = sa.table(
        'firmware_programs', sa.column('key'), sa.column('name'), sa.column('description'),
        sa.column('profile'), sa.column('variables', sa.JSON()), sa.column('source_files', sa.JSON()),
        sa.column('revision'),
    )
    for key, name, description in (
        ('lily_led_strip', 'RGB Light', 'RGB lighting and schedules'),
        ('lily_v2', 'Light + Music', 'RGB lighting, music, schedules and touch buttons'),
    ):
        if bind.scalar(sa.select(programs.c.key).where(programs.c.key == key)) is None:
            bind.execute(programs.insert().values(key=key, name=name, description=description,
                                                  profile=key, variables={}, source_files=[], revision=1))
        bind.execute(sa.text(
            'UPDATE device_models SET firmware_program_key = :key '
            'WHERE key = :key AND firmware_program_key IS NULL'
        ), {'key': key})


def downgrade():
    with op.batch_alter_table('device_models') as batch:
        batch.drop_index('ix_device_models_firmware_program_key')
        batch.drop_constraint('fk_device_models_firmware_program', type_='foreignkey')
        batch.drop_column('firmware_program_key')
    op.drop_table('firmware_programs')
