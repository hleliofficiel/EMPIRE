"""Project portfolio and the self-improvement guard rails."""
from __future__ import annotations

import pytest

from app.models import Product, Project, TaskRecord
from app.services import finance, improvements, portfolio


def _project(db, **kwargs) -> Project:
    data = dict(name="Alpha Tool", slug="alpha-tool", status="approved", budget_cents=2000)
    data.update(kwargs)
    project = Project(**data)
    db.add(project)
    db.flush()
    return project


def test_project_launch_requires_a_ready_product(db):
    project = _project(db)
    db.commit()
    with pytest.raises(ValueError):
        portfolio.launch(db, project.id)

    db.add(Product(slug="alpha", name="Alpha", price_cents=1000, project_id=project.id, status="draft"))
    db.commit()
    with pytest.raises(ValueError):
        portfolio.launch(db, project.id)

    product = db.query(Product).filter_by(slug="alpha").one()
    product.status = "ready"
    db.commit()
    launched = portfolio.launch(db, project.id)
    assert launched.status == "live"
    assert launched.launched_at is not None


def test_project_budget_approval_cannot_exceed_cash(db, settings):
    project = _project(db, budget_cents=500000)
    db.commit()
    with pytest.raises(finance.SpendingError):
        portfolio.approve_project(db, project.id, settings=settings)


def test_project_stop_records_reason(db):
    project = _project(db, status="live")
    db.commit()
    stopped = portfolio.stop(db, project.id, "no revenue after 30 days")
    db.commit()
    assert stopped.status == "stopped"
    assert stopped.stop_reason == "no revenue after 30 days"
    assert stopped.stopped_at is not None


def test_improvement_detection_from_repeated_failures(db, settings):
    for index in range(2):
        db.add(TaskRecord(title=f"fail {index}", assigned_to="sales", kind="follow_up", status="failed"))
    db.commit()
    found = improvements.detect_from_failures(db, threshold=2)
    db.commit()
    assert len(found) == 1
    assert "follow_up" in found[0].title

    # A second detection does not duplicate the proposal.
    again = improvements.detect_from_failures(db, threshold=2)
    assert again[0].id == found[0].id


def test_protected_settings_cannot_be_changed_automatically(db):
    proposal = improvements.propose(
        db,
        title="Raise automatic spending",
        area="finance",
        problem="Limit feels low",
        proposal="Increase auto spend to infinity",
        expected_benefit="none",
    )
    db.commit()
    with pytest.raises(PermissionError):
        improvements.apply(db, proposal.id, settings_key="auto_spend_limit_cents", new_value="999999")
    with pytest.raises(PermissionError):
        improvements.apply(db, proposal.id, settings_key="owner_telegram_id", new_value="1")

    applied = improvements.apply(db, proposal.id, settings_key="max_task_attempts", new_value="5")
    db.commit()
    assert applied.status == "applied"
    assert '"max_task_attempts"' in applied.applied_change

    rolled = improvements.rollback(db, applied.id)
    db.commit()
    assert rolled.status == "rolled_back"
    assert rolled.rolled_back_at is not None
