"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-01

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "model_runs",
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data_version", sa.Text(), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'success'"), nullable=False),
        sa.Column(
            "horizons",
            postgresql.ARRAY(sa.Integer()),
            server_default=sa.text("'{}'::integer[]"),
            nullable=False,
        ),
        sa.Column(
            "metrics",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status in ('running', 'success', 'failed')",
            name="model_runs_status_check",
        ),
        sa.PrimaryKeyConstraint("run_id"),
    )

    op.create_table(
        "cell_registry",
        sa.Column("cell_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("lat_c", sa.Double(), nullable=False),
        sa.Column("lon_c", sa.Double(), nullable=False),
        sa.Column("province", sa.Text(), nullable=True),
        sa.Column("island", sa.Text(), nullable=True),
        sa.Column("peat_pct", sa.Double(), nullable=True),
        sa.Column("is_land", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("cell_id"),
    )

    op.create_table(
        "predictions_latest",
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("cell_id", sa.BigInteger(), nullable=False),
        sa.Column("lat_c", sa.Double(), nullable=False),
        sa.Column("lon_c", sa.Double(), nullable=False),
        sa.Column("score", sa.Double(), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("province", sa.Text(), nullable=True),
        sa.Column("island", sa.Text(), nullable=True),
        sa.Column("peat_pct", sa.Double(), nullable=True),
        sa.Column(
            "drivers",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "horizon_days between 0 and 31",
            name="predictions_latest_horizon_days_check",
        ),
        sa.CheckConstraint(
            "score >= 0 and score <= 1",
            name="predictions_latest_score_check",
        ),
        sa.CheckConstraint(
            "level between 1 and 4",
            name="predictions_latest_level_check",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["model_runs.run_id"],
            name="predictions_latest_run_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("run_id", "horizon_days", "cell_id"),
    )
    op.create_index(
        "idx_predictions_latest_horizon_level",
        "predictions_latest",
        ["horizon_days", "level"],
    )
    op.create_index(
        "idx_predictions_latest_province",
        "predictions_latest",
        ["province", "horizon_days"],
    )
    op.create_index(
        "idx_predictions_latest_target_date",
        "predictions_latest",
        ["target_date"],
    )

    op.create_table(
        "hotspots_recent",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lon", sa.Double(), nullable=False),
        sa.Column("cell_id", sa.BigInteger(), nullable=True),
        sa.Column("confidence", sa.Text(), nullable=True),
        sa.Column("frp", sa.Double(), nullable=True),
        sa.Column("satellite", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), server_default=sa.text("'FIRMS_NRT'"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "confidence in ('l', 'n', 'h')",
            name="hotspots_recent_confidence_check",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_hotspots_recent_observed_at",
        "hotspots_recent",
        ["observed_at"],
        postgresql_using="btree",
    )
    op.create_index(
        "idx_hotspots_recent_cell_id",
        "hotspots_recent",
        ["cell_id", "observed_at"],
    )

    op.create_table(
        "region_daily",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("region_name", sa.Text(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("max_level", sa.SmallInteger(), nullable=False),
        sa.Column("max_score", sa.Double(), nullable=False),
        sa.Column("high_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "very_high_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("cell_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "level in ('province', 'kabupaten')",
            name="region_daily_level_check",
        ),
        sa.CheckConstraint(
            "max_level between 1 and 4",
            name="region_daily_max_level_check",
        ),
        sa.PrimaryKeyConstraint("date", "level", "region_name", "horizon_days"),
    )
    op.create_index(
        "idx_region_daily_lookup",
        "region_daily",
        ["date", "level", "horizon_days"],
    )

    op.create_table(
        "metrics_daily",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=False),
        sa.Column("precision", sa.Double(), nullable=True),
        sa.Column("recall", sa.Double(), nullable=True),
        sa.Column("f1", sa.Double(), nullable=True),
        sa.Column("pr_auc", sa.Double(), nullable=True),
        sa.Column("base_rate", sa.Double(), nullable=True),
        sa.Column("n_positive", sa.Integer(), nullable=True),
        sa.Column("n_predicted", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("date", "horizon_days", "model_version"),
    )
    op.create_index(
        "idx_metrics_daily_lookup",
        "metrics_daily",
        ["date", "horizon_days"],
    )


def downgrade() -> None:
    op.drop_index("idx_metrics_daily_lookup", table_name="metrics_daily")
    op.drop_table("metrics_daily")

    op.drop_index("idx_region_daily_lookup", table_name="region_daily")
    op.drop_table("region_daily")

    op.drop_index("idx_hotspots_recent_cell_id", table_name="hotspots_recent")
    op.drop_index("idx_hotspots_recent_observed_at", table_name="hotspots_recent")
    op.drop_table("hotspots_recent")

    op.drop_index("idx_predictions_latest_target_date", table_name="predictions_latest")
    op.drop_index("idx_predictions_latest_province", table_name="predictions_latest")
    op.drop_index("idx_predictions_latest_horizon_level", table_name="predictions_latest")
    op.drop_table("predictions_latest")

    op.drop_table("cell_registry")
    op.drop_table("model_runs")
