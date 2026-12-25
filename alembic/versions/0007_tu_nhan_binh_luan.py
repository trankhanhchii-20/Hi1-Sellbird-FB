"""tu nhan binh luan"""

import sqlalchemy as sa

from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('auto_comment', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('comments', sa.Column('reply_text', sa.Text(), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('comments', 'reply_text')
    op.drop_column('pages', 'auto_comment')
