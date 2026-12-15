"""Service Acquisition Manager.

Every new external service must answer six questions before it is requested:
why it is needed, which task needs it, alternatives, cost, benefit, and whether
an existing resource already covers the need.
"""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import OwnerRequest, ServiceRequirement
from . import audit, owner_requests
from .notifications import Sender

REQUIRED_ANSWERS = (
    "why_needed",
    "task_reference",
    "alternatives",
    "estimated_cost_cents",
    "expected_benefit",
    "existing_coverage",
)


def coverage(db: Session, settings: Settings | None = None) -> dict[str, bool]:
    settings = settings or get_settings()
    return {
        "search_api": settings.research_enabled,
        "ai_provider": settings.ai_enabled,
        "email": _configured(db, "email"),
        "payment": _configured(db, "payment")
        or bool(settings.stripe_secret_key or settings.paypal_client_id),
        "domain": _configured(db, "domain"),
        "hosting": True,  # the VPS is supplied by the owner
    }


def _configured(db: Session, category: str) -> bool:
    row = db.execute(
        select(ServiceRequirement).where(
            ServiceRequirement.category == category, ServiceRequirement.status == "verified"
        )
    ).scalars().first()
    return row is not None


def propose(
    db: Session,
    *,
    name: str,
    category: str,
    requested_by: str,
    why_needed: str,
    task_reference: str,
    alternatives: list[str],
    estimated_cost_cents: int,
    expected_benefit: str,
    existing_coverage: str,
    provider: str = "",
    needs_owner: bool = True,
    task_id: int | None = None,
    sender: Sender | None = None,
    settings: Settings | None = None,
) -> ServiceRequirement:
    settings = settings or get_settings()
    if category in coverage(db, settings) and coverage(db, settings)[category]:
        raise ValueError(f"existing resource already covers category '{category}'")
    if not alternatives:
        raise ValueError("at least one alternative must be documented")
    if estimated_cost_cents < 0:
        raise ValueError("estimated cost cannot be negative")

    requirement = ServiceRequirement(
        name=name,
        category=category,
        requested_by=requested_by,
        why_needed=why_needed,
        task_reference=task_reference,
        alternatives=json.dumps(alternatives, ensure_ascii=False),
        existing_coverage=existing_coverage,
        estimated_cost_cents=estimated_cost_cents,
        expected_benefit=expected_benefit,
        provider=provider,
        needs_owner=needs_owner,
        status="proposed",
    )
    db.add(requirement)
    db.flush()

    request: OwnerRequest | None = None
    if needs_owner:
        request = owner_requests.create(
            db,
            service=name,
            requested_by=requested_by,
            reason=why_needed,
            required_action=(
                f"Create or authorize the {category} account for {name} and complete any identity, "
                "business or payment verification. Then reply /owner_approve with the reference."
            ),
            expected_benefit=expected_benefit,
            alternatives=alternatives,
            estimated_cost_cents=estimated_cost_cents,
            task_id=task_id,
            sender=sender,
        )
        requirement.owner_request_id = request.id
        requirement.status = "owner_action"

    audit.record(
        db,
        actor=requested_by,
        action="service.proposed",
        entity="service_requirement",
        entity_id=requirement.id,
        data={"name": name, "category": category, "cost_cents": estimated_cost_cents},
    )
    db.flush()
    return requirement


def mark(db: Session, requirement_id: int, status: str, provider: str = "") -> ServiceRequirement:
    if status not in ("configured", "verified", "rejected"):
        raise ValueError("invalid status")
    requirement = db.get(ServiceRequirement, requirement_id)
    if requirement is None:
        raise ValueError("requirement not found")
    requirement.status = status
    if provider:
        requirement.provider = provider
    audit.record(
        db,
        actor="owner" if status == "verified" else "system",
        action="service.status_changed",
        entity="service_requirement",
        entity_id=requirement.id,
        data={"status": status},
    )
    db.flush()
    return requirement


def open_requirements(db: Session) -> list[ServiceRequirement]:
    return list(
        db.execute(
            select(ServiceRequirement)
            .where(ServiceRequirement.status.in_(("proposed", "owner_action", "configured")))
            .order_by(ServiceRequirement.id.asc())
        ).scalars()
    )
