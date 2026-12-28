"""cau tin tu dong dat ben Meta Business Suite, theo tung Page"""

import sqlalchemy as sa

from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('meta_auto_text', sa.Text(), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('pages', 'meta_auto_text')
