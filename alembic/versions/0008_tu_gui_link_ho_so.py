"""tu gui link ho so"""

import sqlalchemy as sa

from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('auto_link', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    op.drop_column('pages', 'auto_link')
