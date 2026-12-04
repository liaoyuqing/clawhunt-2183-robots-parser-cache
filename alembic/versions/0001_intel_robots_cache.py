"""
建立 intel_robots_cache 表。

业务表统一含 id(UUID) / org_id / site_id / created_at / created_by / updated_at /
deleted_at（软删除）。
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_intel_robots_cache"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intel_robots_cache",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("host", sa.String(length=255), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("outcome", sa.String(length=32), nullable=False, server_default="ok"),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("truncated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False, server_default="system"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "site_id", "host", name="uq_intel_robots_cache_host"),
    )


def downgrade() -> None:
    op.drop_table("intel_robots_cache")
