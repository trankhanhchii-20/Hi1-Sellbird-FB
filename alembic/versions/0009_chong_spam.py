"""chong spam: ghi chu cua Page, gio agent tu nhan binh luan"""

import sqlalchemy as sa

from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('notice', sa.Text(), server_default='', nullable=False))
    op.add_column('comments', sa.Column('auto_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('comments', 'auto_at')
    op.drop_column('pages', 'notice')
