"""phase13_lims_qc_specimen_critical_ack

Revision ID: acf0f202d9eb
Revises: 9cd2b2c8fb05
Create Date: 2026-12-15 17:58:54.788128
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "acf0f202d9eb"
down_revision = "9cd2b2c8fb05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lab_qc_runs",
        sa.Column("test_id", sa.String(length=36), nullable=False),
        sa.Column("analyzer_id", sa.String(length=64), nullable=False),
        sa.Column("control_material_id", sa.String(length=64), nullable=False),
        sa.Column("control_level", sa.String(length=24), nullable=False),
        sa.Column("target_mean", sa.Float(), nullable=False),
        sa.Column("target_sd", sa.Float(), nullable=False),
        sa.Column("expected_low", sa.Float(), nullable=False),
        sa.Column("expected_high", sa.Float(), nullable=False),
        sa.Column("observed_value", sa.Float(), nullable=False),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("qc_status", sa.String(length=24), nullable=False),
        sa.Column("westgard_violations", sa.JSON(), nullable=False),
        sa.Column("performed_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("performed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(
            ["test_id"],
            ["lab_test_catalog.id"],
            name=op.f("fk_lab_qc_runs_test_id_lab_test_catalog"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_lab_qc_runs")),
    )
    op.create_index(op.f("ix_lab_qc_runs_analyzer_id"), "lab_qc_runs", ["analyzer_id"], unique=False)
    op.create_index(op.f("ix_lab_qc_runs_organization_id"), "lab_qc_runs", ["organization_id"], unique=False)
    op.create_index(op.f("ix_lab_qc_runs_performed_at"), "lab_qc_runs", ["performed_at"], unique=False)
    op.create_index(op.f("ix_lab_qc_runs_qc_status"), "lab_qc_runs", ["qc_status"], unique=False)
    op.create_index(op.f("ix_lab_qc_runs_test_id"), "lab_qc_runs", ["test_id"], unique=False)

    with op.batch_alter_table("lab_results", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("critical_classification", sa.String(length=32), nullable=False, server_default="none")
        )
        batch_op.add_column(sa.Column("criticality_reason", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("acknowledgment_status", sa.String(length=24), nullable=False, server_default="not_required")
        )
        batch_op.add_column(sa.Column("acknowledged_by_user_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column("escalation_status", sa.String(length=24), nullable=False, server_default="none")
        )
        batch_op.create_index(op.f("ix_lab_results_acknowledgment_status"), ["acknowledgment_status"], unique=False)
        batch_op.create_index(op.f("ix_lab_results_escalation_status"), ["escalation_status"], unique=False)

    with op.batch_alter_table("lab_samples", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("rejection_status", sa.String(length=24), nullable=False, server_default="none")
        )
        batch_op.add_column(sa.Column("rejection_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("rejected_by_user_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column("recollection_required", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(sa.Column("parent_specimen_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("collection_attempt", sa.Integer(), nullable=False, server_default="1"))
        batch_op.add_column(sa.Column("lifecycle_history", sa.JSON(), nullable=False, server_default="[]"))
        batch_op.create_index(op.f("ix_lab_samples_parent_specimen_id"), ["parent_specimen_id"], unique=False)
        batch_op.create_index(op.f("ix_lab_samples_processing_status"), ["processing_status"], unique=False)
        batch_op.create_index(op.f("ix_lab_samples_rejection_status"), ["rejection_status"], unique=False)
        batch_op.create_foreign_key(
            op.f("fk_lab_samples_parent_specimen_id_lab_samples"),
            "lab_samples",
            ["parent_specimen_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("lab_samples", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("fk_lab_samples_parent_specimen_id_lab_samples"), type_="foreignkey")
        batch_op.drop_index(op.f("ix_lab_samples_rejection_status"))
        batch_op.drop_index(op.f("ix_lab_samples_processing_status"))
        batch_op.drop_index(op.f("ix_lab_samples_parent_specimen_id"))
        batch_op.drop_column("lifecycle_history")
        batch_op.drop_column("collection_attempt")
        batch_op.drop_column("parent_specimen_id")
        batch_op.drop_column("recollection_required")
        batch_op.drop_column("rejected_at")
        batch_op.drop_column("rejected_by_user_id")
        batch_op.drop_column("rejection_reason")
        batch_op.drop_column("rejection_status")

    with op.batch_alter_table("lab_results", schema=None) as batch_op:
        batch_op.drop_index(op.f("ix_lab_results_escalation_status"))
        batch_op.drop_index(op.f("ix_lab_results_acknowledgment_status"))
        batch_op.drop_column("escalation_status")
        batch_op.drop_column("acknowledged_at")
        batch_op.drop_column("acknowledged_by_user_id")
        batch_op.drop_column("acknowledgment_status")
        batch_op.drop_column("criticality_reason")
        batch_op.drop_column("critical_classification")

    op.drop_index(op.f("ix_lab_qc_runs_test_id"), table_name="lab_qc_runs")
    op.drop_index(op.f("ix_lab_qc_runs_qc_status"), table_name="lab_qc_runs")
    op.drop_index(op.f("ix_lab_qc_runs_performed_at"), table_name="lab_qc_runs")
    op.drop_index(op.f("ix_lab_qc_runs_organization_id"), table_name="lab_qc_runs")
    op.drop_index(op.f("ix_lab_qc_runs_analyzer_id"), table_name="lab_qc_runs")
    op.drop_table("lab_qc_runs")
