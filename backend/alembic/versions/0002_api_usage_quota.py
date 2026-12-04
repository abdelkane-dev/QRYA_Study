"""Quota quotidien du moteur API par utilisateur (table api_usage_daily)

Revision ID: 0002_api_usage_quota
Revises: 0001_initial
Create Date: 2026-12-02 19:56:11.571532
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import app.models.base


revision: str = '0002_api_usage_quota'
down_revision: Union[str, None] = '0001_initial'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('api_usage_daily',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('generations', sa.Integer(), nullable=False),
    sa.Column('tokens', sa.Integer(), nullable=False),
    sa.Column('updated_at', app.models.base.UTCDateTime(timezone=True), nullable=False),
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_api_usage_daily_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_api_usage_daily')),
    sa.UniqueConstraint('user_id', 'day', name='uq_api_usage_daily_user_day')
    )
    with op.batch_alter_table('api_usage_daily', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_api_usage_daily_user_id'), ['user_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('api_usage_daily', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_api_usage_daily_user_id'))

    op.drop_table('api_usage_daily')
