"""hyperlocal + ads tables

Revision ID: b8d21f7c9044
Revises: fdf9b5cb0bf3
Create Date: 2026-11-12 16:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'b8d21f7c9044'
down_revision: Union[str, None] = 'fdf9b5cb0bf3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('location_profiles',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('country', sa.String(length=80), nullable=False),
    sa.Column('county', sa.String(length=120), nullable=True),
    sa.Column('town', sa.String(length=120), nullable=True),
    sa.Column('estate', sa.String(length=120), nullable=True),
    sa.Column('postal_code', sa.String(length=20), nullable=True),
    sa.Column('radius_km', sa.Integer(), nullable=True),
    sa.Column('primary_service_area', sa.String(length=200), nullable=True),
    sa.Column('secondary_service_areas', postgresql.JSONB(), nullable=True),
    sa.Column('excluded_areas', postgresql.JSONB(), nullable=True),
    sa.Column('languages', postgresql.JSONB(), nullable=True),
    sa.Column('audience_notes', sa.Text(), nullable=True),
    sa.Column('is_default', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'name', name='uq_location_profile_org_name')
    )
    op.create_index('ix_location_profiles_org', 'location_profiles', ['organization_id'], unique=False)

    op.create_table('page_service_areas',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('page_id', sa.UUID(), nullable=False),
    sa.Column('location_profile_id', sa.UUID(), nullable=True),
    sa.Column('area_label', sa.String(length=200), nullable=False),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['location_profile_id'], ['location_profiles.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['page_id'], ['social_pages.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('page_id', 'location_profile_id', name='uq_page_area_profile')
    )
    op.create_index('ix_page_service_areas_page', 'page_service_areas', ['page_id'], unique=False)

    op.create_table('location_content_strategies',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('page_id', sa.UUID(), nullable=False),
    sa.Column('location_profile_id', sa.UUID(), nullable=True),
    sa.Column('topics', postgresql.JSONB(), nullable=True),
    sa.Column('seasonal_opportunities', postgresql.JSONB(), nullable=True),
    sa.Column('local_terminology', postgresql.JSONB(), nullable=True),
    sa.Column('community_notes', sa.Text(), nullable=True),
    sa.Column('language', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['location_profile_id'], ['location_profiles.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['page_id'], ['social_pages.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('page_id', 'location_profile_id', name='uq_location_strategy_page_profile')
    )
    op.create_index('ix_location_strategies_page', 'location_content_strategies', ['page_id'], unique=False)

    op.create_table('advertising_accounts',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('connected_by_user_id', sa.UUID(), nullable=False),
    sa.Column('external_account_id', sa.String(length=100), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('currency', sa.String(length=8), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('meta_permissions', postgresql.JSONB(), nullable=True),
    sa.Column('connected_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('disconnected_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['connected_by_user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'external_account_id', name='uq_adaccount_org_external')
    )
    op.create_index('ix_advertising_accounts_organization_id', 'advertising_accounts', ['organization_id'])

    op.create_table('advertising_campaigns',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('account_id', sa.UUID(), nullable=False),
    sa.Column('page_id', sa.UUID(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('objective', sa.String(length=40), nullable=False),
    sa.Column('special_ad_category', sa.String(length=80), nullable=True),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('budget_mode', sa.String(length=20), nullable=False),
    sa.Column('budget_minor', sa.Integer(), nullable=False),
    sa.Column('currency', sa.String(length=8), nullable=False),
    sa.Column('start_date', sa.DateTime(timezone=True), nullable=True),
    sa.Column('end_date', sa.DateTime(timezone=True), nullable=True),
    sa.Column('locations_snapshot', postgresql.JSONB(), nullable=True),
    sa.Column('budget_confirmed', sa.Boolean(), nullable=False),
    sa.Column('spent_minor', sa.Integer(), nullable=False),
    sa.Column('meta_campaign_id', sa.String(length=100), nullable=True),
    sa.Column('launched_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('launch_error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['account_id'], ['advertising_accounts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['page_id'], ['social_pages.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ad_campaigns_org_status', 'advertising_campaigns', ['organization_id', 'status'], unique=False)

    op.create_table('advertising_ad_sets',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('campaign_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('daily_budget_minor', sa.Integer(), nullable=True),
    sa.Column('lifetime_budget_minor', sa.Integer(), nullable=True),
    sa.Column('optimization_goal', sa.String(length=80), nullable=True),
    sa.Column('targeting', postgresql.JSONB(), nullable=True),
    sa.Column('meta_adset_id', sa.String(length=100), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['campaign_id'], ['advertising_campaigns.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ad_sets_campaign', 'advertising_ad_sets', ['campaign_id'], unique=False)

    op.create_table('advertising_creatives',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('campaign_id', sa.UUID(), nullable=False),
    sa.Column('content_id', sa.UUID(), nullable=True),
    sa.Column('page_id', sa.UUID(), nullable=True),
    sa.Column('format', sa.String(length=40), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('headline', sa.String(length=200), nullable=True),
    sa.Column('link', sa.String(length=500), nullable=True),
    sa.Column('media_asset_id', sa.UUID(), nullable=True),
    sa.Column('meta_creative_id', sa.String(length=100), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['campaign_id'], ['advertising_campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['content_id'], ['generated_content.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['media_asset_id'], ['media_assets.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['page_id'], ['social_pages.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ad_creatives_campaign', 'advertising_creatives', ['campaign_id'], unique=False)

    op.create_table('advertising_budget_limits',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('scope', sa.String(length=20), nullable=False),
    sa.Column('ad_account_id', sa.UUID(), nullable=True),
    sa.Column('ad_campaign_id', sa.UUID(), nullable=True),
    sa.Column('daily_limit_minor', sa.Integer(), nullable=True),
    sa.Column('monthly_limit_minor', sa.Integer(), nullable=True),
    sa.Column('currency', sa.String(length=8), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['ad_account_id'], ['advertising_accounts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['ad_campaign_id'], ['advertising_campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ad_budget_limits_org', 'advertising_budget_limits', ['organization_id'], unique=False)

    op.create_table('advertising_approval_records',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('campaign_id', sa.UUID(), nullable=False),
    sa.Column('requested_by', sa.UUID(), nullable=True),
    sa.Column('decided_by', sa.UUID(), nullable=True),
    sa.Column('decision', sa.String(length=20), nullable=True),
    sa.Column('budget_confirmed', sa.Boolean(), nullable=False),
    sa.Column('budget_minor', sa.Integer(), nullable=False),
    sa.Column('budget_mode', sa.String(length=20), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('requested_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['campaign_id'], ['advertising_campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['decided_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requested_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ad_approvals_campaign', 'advertising_approval_records', ['campaign_id'], unique=False)

    op.create_table('campaign_locations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('organic_campaign_id', sa.UUID(), nullable=True),
    sa.Column('ad_campaign_id', sa.UUID(), nullable=True),
    sa.Column('location_profile_id', sa.UUID(), nullable=True),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('radius_km', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['ad_campaign_id'], ['advertising_campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['location_profile_id'], ['location_profiles.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organic_campaign_id'], ['campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('location_profile_id', 'organic_campaign_id', 'ad_campaign_id', name='uq_campaign_location')
    )
    op.create_index('ix_campaign_locations_org', 'campaign_locations', ['organization_id'], unique=False)

    op.create_table('geographic_campaign_metrics',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('ad_campaign_id', sa.UUID(), nullable=True),
    sa.Column('organic_campaign_id', sa.UUID(), nullable=True),
    sa.Column('page_id', sa.UUID(), nullable=True),
    sa.Column('dedup_key', sa.String(length=120), nullable=False),
    sa.Column('location_label', sa.String(length=200), nullable=False),
    sa.Column('metric_date', sa.Date(), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('reach', sa.Integer(), nullable=True),
    sa.Column('impressions', sa.Integer(), nullable=True),
    sa.Column('engagement', sa.Integer(), nullable=True),
    sa.Column('clicks', sa.Integer(), nullable=True),
    sa.Column('leads', sa.Integer(), nullable=True),
    sa.Column('spend_minor', sa.Integer(), nullable=True),
    sa.Column('currency', sa.String(length=8), nullable=True),
    sa.Column('cost_per_result_minor', sa.Integer(), nullable=True),
    sa.Column('extra', postgresql.JSONB(), nullable=True),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['ad_campaign_id'], ['advertising_campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organic_campaign_id'], ['campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['page_id'], ['social_pages.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'dedup_key', 'metric_date', name='uq_geo_metric_row')
    )
    op.create_index('ix_geo_metrics_campaign', 'geographic_campaign_metrics', ['organization_id', 'ad_campaign_id'], unique=False)

    op.create_table('local_leads',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('page_id', sa.UUID(), nullable=True),
    sa.Column('ad_campaign_id', sa.UUID(), nullable=True),
    sa.Column('organic_campaign_id', sa.UUID(), nullable=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('phone', sa.String(length=40), nullable=True),
    sa.Column('email', sa.String(length=200), nullable=True),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('location_label', sa.String(length=200), nullable=True),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['ad_campaign_id'], ['advertising_campaigns.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organic_campaign_id'], ['campaigns.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['page_id'], ['social_pages.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_local_leads_org_status', 'local_leads', ['organization_id', 'status'], unique=False)

    op.create_table('campaign_conversion_events',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('ad_campaign_id', sa.UUID(), nullable=True),
    sa.Column('organic_campaign_id', sa.UUID(), nullable=True),
    sa.Column('lead_id', sa.UUID(), nullable=True),
    sa.Column('event_type', sa.String(length=24), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('location_label', sa.String(length=200), nullable=True),
    sa.Column('value_minor', sa.Integer(), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['ad_campaign_id'], ['advertising_campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['lead_id'], ['local_leads.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organic_campaign_id'], ['campaigns.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_conversion_events_campaign', 'campaign_conversion_events', ['organization_id', 'ad_campaign_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_conversion_events_campaign', table_name='campaign_conversion_events')
    op.drop_table('campaign_conversion_events')
    op.drop_index('ix_local_leads_org_status', table_name='local_leads')
    op.drop_table('local_leads')
    op.drop_index('ix_geo_metrics_campaign', table_name='geographic_campaign_metrics')
    op.drop_table('geographic_campaign_metrics')
    op.drop_index('ix_campaign_locations_org', table_name='campaign_locations')
    op.drop_table('campaign_locations')
    op.drop_index('ix_ad_approvals_campaign', table_name='advertising_approval_records')
    op.drop_table('advertising_approval_records')
    op.drop_index('ix_ad_budget_limits_org', table_name='advertising_budget_limits')
    op.drop_table('advertising_budget_limits')
    op.drop_index('ix_ad_creatives_campaign', table_name='advertising_creatives')
    op.drop_table('advertising_creatives')
    op.drop_index('ix_ad_sets_campaign', table_name='advertising_ad_sets')
    op.drop_table('advertising_ad_sets')
    op.drop_index('ix_ad_campaigns_org_status', table_name='advertising_campaigns')
    op.drop_table('advertising_campaigns')
    op.drop_table('advertising_accounts')
    op.drop_index('ix_location_strategies_page', table_name='location_content_strategies')
    op.drop_table('location_content_strategies')
    op.drop_index('ix_page_service_areas_page', table_name='page_service_areas')
    op.drop_table('page_service_areas')
    op.drop_index('ix_location_profiles_org', table_name='location_profiles')
    op.drop_table('location_profiles')
