"""field evidence state, OCR quality kept apart from confidence, chat time index

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('extracted_fields') as b:
        b.add_column(sa.Column('ocr_quality', sa.Float(), nullable=True))
        b.add_column(sa.Column('state', sa.String(length=16), nullable=False, server_default='extracted'))
        b.add_column(sa.Column('alternatives', sa.JSON(), nullable=True))
    op.create_index('ix_chat_messages_created_at', 'chat_messages', ['created_at'])
    op.create_index('ix_documents_processed_at', 'documents', ['processed_at'])


def downgrade() -> None:
    op.drop_index('ix_documents_processed_at', table_name='documents')
    op.drop_index('ix_chat_messages_created_at', table_name='chat_messages')
    with op.batch_alter_table('extracted_fields') as b:
        b.drop_column('alternatives')
        b.drop_column('state')
        b.drop_column('ocr_quality')
