"""Skills library: a large catalog of reusable skills for the organization.

This service seeds a broad library of procedural skills into the layered
memory system so every agent can discover and reuse them. The catalog is
deterministic and offline; no network or API keys are required.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MemorySkill
from . import memory_cortex

# Each entry: (name, description, category)
_SKILL_ENTRIES: list[tuple[str, str, str]] = [
    # Research & discovery
    ("market_research_basics", "Find and validate market demand from public sources.", "research"),
    ("competitor_landscape_mapping", "Map competitors, pricing and positioning.", "research"),
    ("customer_interview_synthesis", "Turn interview notes into insights.", "research"),
    ("trend_tracking", "Track emerging trends and signals.", "research"),
    ("niche_discovery", "Identify underserved niches.", "research"),
    ("evidence_logging", "Record sources and evidence for claims.", "research"),
    ("demand_scoring", "Score demand from signals.", "research"),
    ("market_sizing", "Estimate market size and growth.", "research"),
    ("survey_design", "Design and run customer surveys.", "research"),
    ("keyword_research", "Find high-intent search keywords.", "research"),
    ("social_listening", "Monitor social mentions and sentiment.", "research"),
    ("data_collection_plan", "Plan ethical data collection.", "research"),
    ("interview_scripting", "Write neutral interview scripts.", "research"),
    ("persona_building", "Build customer personas from evidence.", "research"),
    ("segmentation_analysis", "Segment customers by behavior.", "research"),
    # Strategy & planning
    ("scenario_planning", "Plan best, base and worst cases.", "strategy"),
    ("unit_economics", "Compute CAC, LTV and margins.", "strategy"),
    ("go_to_market_review", "Review launch readiness.", "strategy"),
    ("pricing_strategy", "Choose pricing models and tiers.", "strategy"),
    ("competitive_positioning", "Position against competitors.", "strategy"),
    ("experiment_design", "Design measurable experiments.", "strategy"),
    ("kpi_definition", "Define leading and lagging KPIs.", "strategy"),
    ("roadmap_alignment", "Align roadmap with strategy.", "strategy"),
    ("risk_register", "Maintain a risk register.", "strategy"),
    ("decision_logging", "Log decisions and rationale.", "strategy"),
    ("capacity_planning", "Plan team and resource capacity.", "strategy"),
    ("stakeholder_updates", "Write clear stakeholder updates.", "strategy"),
    ("prioritization_frameworks", "Apply RICE/MoSCoW prioritization.", "strategy"),
    ("swot_analysis", "Run SWOT analysis.", "strategy"),
    ("okr_setting", "Set objectives and key results.", "strategy"),
    # Product & UX
    ("user_research", "Plan and run user research.", "product"),
    ("wireframing", "Create low-fidelity wireframes.", "product"),
    ("prototyping", "Build clickable prototypes.", "product"),
    ("feature_prioritization", "Prioritize features by value.", "product"),
    ("usability_testing", "Run usability tests.", "product"),
    ("roadmap_planning", "Plan product roadmap.", "product"),
    ("feedback_analysis", "Analyze user feedback.", "product"),
    ("value_proposition", "Craft value propositions.", "product"),
    ("journey_mapping", "Map customer journeys.", "product"),
    ("accessibility_review", "Review accessibility (WCAG).", "product"),
    ("onboarding_design", "Design onboarding flows.", "product"),
    ("retention_analysis", "Analyze retention and churn.", "product"),
    ("a_b_testing", "Design A/B tests.", "product"),
    ("product_analytics", "Track product usage metrics.", "product"),
    ("release_notes", "Write clear release notes.", "product"),
    # Engineering & QA
    ("debugging", "Systematic debugging workflow.", "engineering"),
    ("refactoring", "Safe refactoring steps.", "engineering"),
    ("code_review", "Review code for quality.", "engineering"),
    ("ci_automation", "Automate CI pipelines.", "engineering"),
    ("performance_tuning", "Profile and tune performance.", "engineering"),
    ("accessibility_checks", "Automated accessibility checks.", "engineering"),
    ("security_hardening", "Harden application security.", "engineering"),
    ("documentation", "Write technical documentation.", "engineering"),
    ("test_design", "Design unit and integration tests.", "engineering"),
    ("bug_triage", "Triage and prioritize bugs.", "engineering"),
    ("dependency_management", "Manage dependencies safely.", "engineering"),
    ("migration_planning", "Plan database migrations.", "engineering"),
    ("observability_setup", "Set up logs and metrics.", "engineering"),
    ("error_handling", "Design robust error handling.", "engineering"),
    ("api_design", "Design REST/GraphQL APIs.", "engineering"),
    # Marketing & growth
    ("campaign_planning", "Plan multi-channel campaigns.", "marketing"),
    ("content_strategy", "Build content calendars.", "marketing"),
    ("email_marketing", "Design email sequences.", "marketing"),
    ("social_media", "Manage social channels.", "marketing"),
    ("analytics_review", "Review marketing analytics.", "marketing"),
    ("brand_voice", "Define brand voice.", "marketing"),
    ("landing_page_optimization", "Optimize landing pages.", "marketing"),
    ("conversion_tracking", "Track conversions end to end.", "marketing"),
    ("seo_on_page", "On-page SEO optimization.", "marketing"),
    ("link_building", "Ethical link building.", "marketing"),
    ("influencer_outreach", "Plan influencer outreach.", "marketing"),
    ("webinar_planning", "Plan and run webinars.", "marketing"),
    ("referral_programs", "Design referral programs.", "marketing"),
    ("community_building", "Build user communities.", "marketing"),
    ("growth_experiments", "Run growth experiments.", "marketing"),
    # Sales & CRM
    ("lead_qualification", "Qualify leads with BANT.", "sales"),
    ("pipeline_management", "Manage sales pipeline.", "sales"),
    ("objection_handling", "Handle sales objections.", "sales"),
    ("closing_techniques", "Close deals ethically.", "sales"),
    ("crm_hygiene", "Keep CRM data clean.", "sales"),
    ("proposal_writing", "Write winning proposals.", "sales"),
    ("contract_review", "Review contracts and terms.", "sales"),
    ("revenue_forecasting", "Forecast revenue.", "sales"),
    ("account_mapping", "Map account stakeholders.", "sales"),
    ("discovery_calls", "Run discovery calls.", "sales"),
    ("demo_planning", "Plan product demos.", "sales"),
    ("follow_up_cadence", "Design follow-up cadence.", "sales"),
    ("win_loss_analysis", "Analyze wins and losses.", "sales"),
    ("upsell_strategy", "Plan upsells and expansion.", "sales"),
    ("territory_planning", "Plan sales territories.", "sales"),
    # Customer support
    ("ticket_triage", "Triage support tickets.", "support"),
    ("knowledge_base_writing", "Write help articles.", "support"),
    ("sla_monitoring", "Monitor SLA compliance.", "support"),
    ("customer_empathy", "Empathetic customer communication.", "support"),
    ("root_cause_analysis", "Find root causes of issues.", "support"),
    ("feedback_routing", "Route feedback to teams.", "support"),
    ("satisfaction_tracking", "Track CSAT and NPS.", "support"),
    ("incident_communication", "Communicate incidents clearly.", "support"),
    ("escalation_paths", "Define escalation paths.", "support"),
    ("self_service_design", "Design self-service help.", "support"),
    ("macro_writing", "Write support macros.", "support"),
    ("multilingual_support", "Support multiple languages.", "support"),
    ("refund_handling", "Handle refunds fairly.", "support"),
    ("churn_prevention", "Prevent customer churn.", "support"),
    ("voice_of_customer", "Capture voice of customer.", "support"),
    # Finance & legal
    ("cash_flow_forecasting", "Forecast cash flow.", "finance"),
    ("expense_auditing", "Audit expenses.", "finance"),
    ("tax_preparation", "Prepare tax filings.", "finance"),
    ("financial_reporting", "Produce financial reports.", "finance"),
    ("cost_optimization", "Optimize costs.", "finance"),
    ("profit_analysis", "Analyze profit margins.", "finance"),
    ("invoice_management", "Manage invoices.", "finance"),
    ("compliance_review", "Review compliance.", "finance"),
    ("budget_variance", "Analyze budget variance.", "finance"),
    ("revenue_recognition", "Recognize revenue correctly.", "finance"),
    ("subscription_billing", "Manage subscription billing.", "finance"),
    ("fraud_detection", "Detect fraud patterns.", "finance"),
    ("contract_negotiation", "Negotiate contracts.", "finance"),
    ("vendor_management", "Manage vendors.", "finance"),
    ("audit_preparation", "Prepare for audits.", "finance"),
    # Operations & automation
    ("process_mapping", "Map business processes.", "operations"),
    ("workflow_automation", "Automate workflows.", "operations"),
    ("sop_writing", "Write standard operating procedures.", "operations"),
    ("incident_management", "Manage incidents.", "operations"),
    ("capacity_monitoring", "Monitor system capacity.", "operations"),
    ("backup_testing", "Test backups and restores.", "operations"),
    ("change_management", "Manage changes safely.", "operations"),
    ("vendor_onboarding", "Onboard new vendors.", "operations"),
    ("quality_assurance", "Run QA processes.", "operations"),
    ("documentation_standards", "Set documentation standards.", "operations"),
    ("knowledge_management", "Manage organizational knowledge.", "operations"),
    ("resource_allocation", "Allocate resources.", "operations"),
    ("performance_reviews", "Run performance reviews.", "operations"),
    ("training_programs", "Design training programs.", "operations"),
    ("remote_collaboration", "Enable remote collaboration.", "operations"),
    # Data & analytics
    ("data_cleaning", "Clean and validate data.", "data"),
    ("dashboard_design", "Design KPI dashboards.", "data"),
    ("cohort_analysis", "Run cohort analysis.", "data"),
    ("funnel_analysis", "Analyze conversion funnels.", "data"),
    ("attribution_modeling", "Model marketing attribution.", "data"),
    ("experiment_analysis", "Analyze experiment results.", "data"),
    ("forecasting_models", "Build forecasting models.", "data"),
    ("anomaly_detection", "Detect data anomalies.", "data"),
    ("data_governance", "Govern data quality.", "data"),
    ("metric_definition", "Define clear metrics.", "data"),
    ("reporting_automation", "Automate reports.", "data"),
    ("segmentation_models", "Build segmentation models.", "data"),
    ("lifetime_value", "Compute customer LTV.", "data"),
    ("churn_prediction", "Predict churn.", "data"),
    ("data_visualization", "Visualize data clearly.", "data"),
]

# Build full skill objects
SKILLS: list[dict[str, Any]] = []
for name, description, category in _SKILL_ENTRIES:
    SKILLS.append(
        {
            "name": name,
            "description": description,
            "steps": [
                f"Understand the {category} context and goal.",
                "Gather evidence and constraints.",
                "Execute the skill with measurable output.",
                "Review and record lessons.",
            ],
            "tags": f"{category},skill",
            "category": category,
        }
    )

SKILL_COUNT = len(SKILLS)
assert SKILL_COUNT > 100, SKILL_COUNT


def ensure_seeded(db: Session, settings=None, agent_slug: str = "shared") -> int:
    """Seed all catalog skills into procedural memory. Returns count added."""
    added = 0
    for sk in SKILLS:
        existing = db.execute(
            select(MemorySkill).where(MemorySkill.agent_slug == agent_slug, MemorySkill.name == sk["name"])
        ).scalar_one_or_none()
        if existing is None:
            memory_cortex.learn_skill(
                db,
                agent_slug=agent_slug,
                name=sk["name"],
                description=sk["description"],
                steps=sk["steps"],
                tags=sk["tags"],
            )
            added += 1
    db.flush()
    return added


# Aliases for compatibility with different callers
seed = ensure_seeded
seed_skills = ensure_seeded
seed_all = ensure_seeded
load_skills = ensure_seeded
init_skills = ensure_seeded


def list_skills(db: Session, *, agent_slug: str | None = None, query: str = "", limit: int = 1000) -> list[MemorySkill]:
    slug = agent_slug or "shared"
    return memory_cortex.find_skills(db, agent_slug=slug, query=query, limit=limit)


def search_skills(db: Session, query: str, *, agent_slug: str | None = None, limit: int = 50) -> list[MemorySkill]:
    return list_skills(db, agent_slug=agent_slug, query=query, limit=limit)


def get_skill(db: Session, name: str, *, agent_slug: str | None = None) -> MemorySkill | None:
    slug = agent_slug or "shared"
    return db.execute(
        select(MemorySkill).where(MemorySkill.agent_slug == slug, MemorySkill.name == name)
    ).scalar_one_or_none()


def count_skills(db: Session, *, agent_slug: str | None = None) -> int:
    slug = agent_slug or "shared"
    return len(list(db.execute(select(MemorySkill).where(MemorySkill.agent_slug == slug)).scalars()))


def all_skill_names() -> list[str]:
    return [s["name"] for s in SKILLS]
