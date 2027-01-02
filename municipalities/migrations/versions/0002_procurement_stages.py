"""procurement stage, grouping of the stages of one purchase, and its details"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

TABLE = 'municipality_procurement_links'
STAGES = "stage IN ('BUDGET_APPROVAL', 'INVITATION', 'TENDER_NOTICE', 'AWARD', 'CONTRACT')"


def upgrade() -> None:
    with op.batch_alter_table(TABLE) as t:
        t.add_column(sa.Column('stage', sa.String(length=20), nullable=False, server_default='TENDER_NOTICE'))
        t.add_column(sa.Column('procurement_group', sa.String(length=120), nullable=True))
        t.add_column(sa.Column('event_date', sa.String(length=10), nullable=True))
        t.add_column(sa.Column('title', sa.Text(), nullable=True))
        t.add_column(sa.Column('amount', sa.Float(), nullable=True))
        t.add_column(sa.Column('supplier', sa.Text(), nullable=True))
        t.add_column(sa.Column('url', sa.Text(), nullable=True))
        t.create_index('ix_municipality_procurement_links_procurement_group', ['procurement_group'])
        t.create_check_constraint('ck_procurement_stage', STAGES)


def downgrade() -> None:
    with op.batch_alter_table(TABLE) as t:
        t.drop_constraint('ck_procurement_stage', type_='check')
        t.drop_index('ix_municipality_procurement_links_procurement_group')
        for c in ('url', 'supplier', 'amount', 'title', 'event_date', 'procurement_group', 'stage'):
            t.drop_column(c)
