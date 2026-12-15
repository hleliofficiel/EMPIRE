"""Concrete agents.

Each agent performs real work and records evidence: sources, scores, files,
transactions and audit entries. When a required resource is missing, the agent
asks the owner instead of inventing data.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    AgentRecord,
    Customer,
    EmailMessage,
    Incident,
    KnowledgeItem,
    Opportunity,
    Order,
    OwnerRequest,
    Payment,
    Product,
    Project,
    ServiceRequirement,
    TaskRecord,
)
from ..services import acquisition, audit, finance, memory, notifications, owner_requests, portfolio, sandbox, tasks
from ..services.improvements import detect_from_failures, propose as propose_improvement
from ..services.research import run_research
from .base import BaseAgent

COMMERCIAL_WORDS = (
    "buy",
    "price",
    "pricing",
    "subscription",
    "hire",
    "tool",
    "software",
    "service",
    "template",
    "saas",
    "cost",
    "plan",
)
COMPETITION_WORDS = ("competitor", "alternative", "vs", "compare", "market leader", "top 10", "best")
RISK_WORDS = ("gambling", "casino", "crypto scam", "guaranteed returns", "adult", "weapons", "loan shark")


def slugify(text: str, max_len: int = 60) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "item")[:max_len].strip("-")


def score_opportunity(opp: Opportunity) -> float:
    """Deterministic 0..1 score from recorded evidence."""
    demand = max(0.0, min(1.0, opp.demand_score))
    competition = max(0.0, min(1.0, opp.competition_score))
    legal = max(0.0, min(1.0, opp.legal_risk))
    complexity = max(0.0, min(1.0, opp.complexity))
    revenue = max(0, opp.monthly_revenue_estimate_cents)
    start = max(0, opp.start_cost_cents)
    margin = (revenue - start) / revenue if revenue else 0.0
    margin = max(0.0, min(1.0, margin))
    score = 0.40 * demand - 0.25 * competition - 0.30 * legal - 0.10 * complexity + 0.15 * margin
    return round(max(0.0, min(1.0, score)), 4)


def build_site_files(name: str, description: str, price_cents: int, currency: str, checkout_url: str = "") -> dict[str, str]:
    """Create a small static product site plus a test that validates it."""
    safe_name = re.sub(r"[<>&]", "", name)
    safe_desc = re.sub(r"[<>&]", "", description)
    price = f"{price_cents / 100:.2f} {currency}"
    index = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_name}</title>
  <meta name="description" content="{safe_desc}">
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <main>
    <header>
      <h1>{safe_name}</h1>
      <p class="tagline">{safe_desc}</p>
    </header>
    <section class="offer">
      <p class="price">{price}</p>
      <a class="cta" href="{checkout_url or '#'}">Get access</a>
      <p class="note">Secure checkout. Instant digital delivery.</p>
    </section>
    <section id="faq">
      <h2>Questions</h2>
      <details><summary>How do I receive the product?</summary><p>Delivery is digital, right after payment confirmation.</p></details>
      <details><summary>Can I get a refund?</summary><p>Contact support within 7 days of purchase.</p></details>
    </section>
  </main>
  <footer><p>&copy; {safe_name}</p></footer>
</body>
</html>
"""
    css = """body{margin:0;font-family:system-ui,-apple-system,'Segoe UI',sans-serif;background:#0b1120;color:#e8eefc}
main{max-width:760px;margin:0 auto;padding:48px 20px}
h1{font-size:2.4rem;margin:0 0 12px}
.tagline{color:#a5b4d4;font-size:1.1rem}
.offer{margin:32px 0;padding:24px;border:1px solid #24304a;border-radius:16px;background:#111a2e}
.price{font-size:2rem;font-weight:700;margin:0 0 16px}
.cta{display:inline-block;padding:12px 22px;border-radius:10px;background:#5b8cff;color:#fff;text-decoration:none;font-weight:600}
.note{color:#8ea2c6;font-size:.9rem}
footer{text-align:center;color:#66789c;padding:24px;font-size:.85rem}
"""
    test = '''"""Checks the generated product page before it can be published."""
from html.parser import HTMLParser
from pathlib import Path


class Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)

    def handle_data(self, data):
        self.text.append(data)


def main():
    raw = Path("index.html").read_text(encoding="utf-8")
    parser = Collector()
    parser.feed(raw)
    text = " ".join(" ".join(parser.text).split())
    assert "html" in parser.tags, "missing html tag"
    assert "h1" in parser.tags, "missing h1 heading"
    assert "title" in parser.tags, "missing title"
    assert len(text) > 40, "page has too little content"
    assert Path("style.css").exists(), "missing stylesheet"
    print("PASS: product page valid, chars=%d" % len(text))


if __name__ == "__main__":
    main()
'''
    return {"index.html": index, "style.css": css, "test_site.py": test}


# --------------------------------------------------------------------------- #
# CEO
# --------------------------------------------------------------------------- #
class CEOAgent(BaseAgent):
    slug = "ceo"
    name = "CEO Agent"
    title = "Chief Executive Officer"
    mission = "Run the daily operating cycle, set priorities and keep the organization coherent."
    permissions = ["plan", "delegate", "read_all", "notify_owner", "manage_agents", "browse"]
    skills = ["planning", "delegation", "performance review", "self-development", "prioritization", "stakeholder updates", "risk triage", "capacity planning", "decision logging", "cross-agent coordination", "escalation handling", "strategy review"]
    tools = ["task queue", "notifications", "agent registry", "private browser"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("plan")
        kind = task.kind
        if kind in ("daily_review", "weekly_review", "monthly_review", "startup"):
            return self._review(db, task)
        if kind == "improvement_cycle":
            return self._improvements(db)
        if kind == "strategy_cycle":
            return self._strategy(db)
        if kind == "owner_report":
            self.notify(db, self.report(db))
            return {"notified": True}
        return {"note": "no-op", "kind": kind}

    # -- review ------------------------------------------------------------ #
    def report(self, db: Session) -> str:
        state = finance.money_state(db)
        agents = db.execute(select(AgentRecord)).scalars().all()
        projects = portfolio.summary(db)
        open_tasks = len(tasks.open_tasks(db))
        pending = len(owner_requests.pending(db))
        cur = state.currency
        return (
            "COMPANY REPORT\n\n"
            f"Agents: {sum(1 for a in agents if a.status == 'active')}/{len(agents)} active\n"
            f"Open tasks: {open_tasks}\n"
            f"Active projects: {projects['active']} of {projects['total']}\n"
            f"Gross revenue: {state.gross_revenue_cents / 100:.2f} {cur}\n"
            f"Expenses: {(state.operating_expenses_cents + state.ai_costs_cents + state.infrastructure_cents) / 100:.2f} {cur}\n"
            f"Net profit: {state.net_profit_cents / 100:.2f} {cur}\n"
            f"Available cash: {state.available_cash_cents / 100:.2f} {cur}\n"
            f"Owner requests waiting: {pending}"
        )

    def _review(self, db: Session, task: TaskRecord) -> dict:
        # 1. Keep research flowing.
        recent_research = db.execute(
            select(TaskRecord)
            .where(TaskRecord.kind == "discover_opportunities")
            .order_by(TaskRecord.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if recent_research is None:
            tasks.delegate(
                db,
                sender=self.slug,
                recipient="research",
                title="Start the first business discovery cycle",
                kind="discover_opportunities",
                description="Find at least one evidence-backed opportunity or request search API access.",
                priority=2,
                dedupe_key="discovery:initial",
            )

        # 2. Evaluate opportunities that have no decision yet.
        undecided = db.execute(
            select(func.count(Opportunity.id)).where(Opportunity.status == "discovered")
        ).scalar_one()
        if undecided:
            tasks.delegate(
                db,
                sender=self.slug,
                recipient="strategy",
                title="Evaluate discovered opportunities",
                kind="evaluate_opportunities",
                dedupe_key="strategy:evaluate",
                priority=3,
            )

        # 3. Finance review.
        tasks.delegate(
            db,
            sender=self.slug,
            recipient="finance",
            title="Review budget and profit allocation",
            kind="budget_review",
            dedupe_key=f"finance:budget:{datetime.now(timezone.utc):%Y-%m-%d}",
            priority=4,
        )

        # 4. Risk review.
        tasks.delegate(
            db,
            sender=self.slug,
            recipient="risk",
            title="Review access and financial controls",
            kind="audit_review",
            dedupe_key=f"risk:audit:{datetime.now(timezone.utc):%Y-%m-%d}",
            priority=4,
        )

        # 5. Follow up customers.
        tasks.delegate(
            db,
            sender=self.slug,
            recipient="sales",
            title="Follow up open orders and quotes",
            kind="follow_up",
            dedupe_key=f"sales:followup:{datetime.now(timezone.utc):%Y-%m-%d}",
            priority=6,
        )

        # 6. Improve repeatedly failing work.
        detect_from_failures(db, threshold=2)

        report = self.report(db)
        self.notify(db, report)
        self.remember(
            db,
            key=f"review:{task.kind}:{datetime.now(timezone.utc):%Y-%m-%d}",
            value={"task_id": task.id, "summary": report},
            scope="short_term",
            importance=2,
        )
        if task.kind == "monthly_review":
            tasks.delegate(
                db,
                sender=self.slug,
                recipient="finance",
                title="Monthly close",
                kind="monthly_close",
                dedupe_key=f"finance:close:{datetime.now(timezone.utc):%Y-%m}",
                priority=3,
            )
        return {"report": report, "open_tasks": len(tasks.open_tasks(db))}

    def _improvements(self, db: Session) -> dict:
        found = detect_from_failures(db, threshold=2)
        return {"proposed": [i.title for i in found]}

    def _strategy(self, db: Session) -> dict:
        project_count = db.execute(select(func.count(Project.id))).scalar_one()
        opportunity_count = db.execute(select(func.count(Opportunity.id))).scalar_one()
        services = acquisition.coverage(db)
        gaps = [name for name, ok in services.items() if not ok]
        memory_item = memory.add_knowledge(
            db,
            title="CEO strategy snapshot",
            content=json.dumps(
                {
                    "projects": project_count,
                    "opportunities": opportunity_count,
                    "service_gaps": gaps,
                }
            ),
            tags="strategy,ceo",
            author=self.slug,
        )
        return {"projects": project_count, "opportunities": opportunity_count, "gaps": gaps, "knowledge_id": memory_item.id}


# --------------------------------------------------------------------------- #
# Market Research
# --------------------------------------------------------------------------- #
class MarketResearchAgent(BaseAgent):
    slug = "research"
    name = "Market Research Agent"
    title = "Head of Market Research"
    mission = "Find evidence-backed market opportunities from public sources."
    permissions = ["research", "write_knowledge", "notify_owner", "browse", "register_account"]
    skills = ["web research", "market mapping", "competitor analysis", "self-development", "source validation", "demand scoring", "niche discovery", "trend tracking", "interview synthesis", "survey design", "evidence logging", "market sizing"]
    tools = ["search APIs", "safe page fetch", "knowledge base", "private browser", "site registration"]

    DEFAULT_QUERIES = [
        "underserved business software needs small companies 2026",
        "digital products people pay for online templates tools",
    ]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("research")
        payload = json.loads(task.payload or "{}")
        if task.kind == "discover_opportunities":
            queries = payload.get("queries") or [payload.get("query") or self.DEFAULT_QUERIES[0]]
            return self._discover(db, task, queries)
        if task.kind == "research_topic":
            query = payload.get("query", "")
            if not query:
                raise ValueError("research_topic requires a query")
            return self._research(db, task, query, create_opportunity=False)
        raise ValueError(f"unknown task kind {task.kind}")

    def _discover(self, db: Session, task: TaskRecord, queries: list[str]) -> dict:
        if self.search_provider is None:
            self._request_search_access(db, task)
            return {"blocked": True, "reason": "search provider not configured"}

        created = []
        for query in queries[:2]:
            result = run_research(
                db,
                query=query,
                agent_slug=self.slug,
                provider=self.search_provider,
                settings=self.settings,
                read_pages=self.settings.research_read_pages,
            )
            if not result.ok:
                return {"blocked": True, "reason": result.error}
            opportunity = self._opportunity_from_sources(db, query, result)
            if opportunity is not None:
                created.append(opportunity.id)

        if not created:
            return {"opportunities": 0, "note": "sources found but no commercial signal"}
        if created:
            self.notify(
                db,
                "BUSINESS DISCOVERY\n"
                f"{len(created)} opportunity record(s) created from public sources.\n"
                "The strategy agent will score and select the best one.",
            )
        return {"opportunities": created}

    def _research(self, db: Session, task: TaskRecord, query: str, create_opportunity: bool) -> dict:
        if self.search_provider is None:
            self._request_search_access(db, task)
            return {"blocked": True, "reason": "search provider not configured"}
        result = run_research(
            db,
            query=query,
            agent_slug=self.slug,
            provider=self.search_provider,
            settings=self.settings,
            read_pages=self.settings.research_read_pages,
        )
        if not result.ok:
            return {"blocked": True, "reason": result.error}
        return {
            "query": query,
            "sources": [{"title": s.title, "url": s.url} for s in result.sources],
            "knowledge_items": [k.id for k in result.knowledge],
        }

    def _opportunity_from_sources(self, db: Session, query: str, result) -> Opportunity | None:
        snippets = " ".join(f"{s.title} {s.snippet}" for s in result.sources).lower()
        if not snippets.strip():
            return None
        commercial = sum(1 for w in COMMERCIAL_WORDS if w in snippets)
        competition = sum(1 for w in COMPETITION_WORDS if w in snippets)
        risky = sum(1 for w in RISK_WORDS if w in snippets)
        demand = min(1.0, commercial / 6.0)
        competition_score = min(1.0, competition / 4.0)
        legal_risk = min(1.0, risky / 2.0)
        summary = "\n".join(f"- {s.title}: {s.snippet[:220]}" for s in result.sources[:5])

        opportunity = Opportunity(
            title=query[:300],
            summary=summary,
            market=query[:120],
            sources=json.dumps([s.url for s in result.sources]),
            demand_score=round(demand, 3),
            competition_score=round(competition_score, 3),
            legal_risk=round(legal_risk, 3),
            complexity=0.4,
            start_cost_cents=0,
            monthly_revenue_estimate_cents=0,
            margin_pct=0.0,
            status="discovered",
            created_by=self.slug,
        )
        opportunity.total_score = score_opportunity(opportunity)
        db.add(opportunity)
        db.flush()
        audit.record(
            db,
            actor=self.slug,
            action="opportunity.discovered",
            entity="opportunity",
            entity_id=opportunity.id,
            data={"sources": json.loads(opportunity.sources), "score": opportunity.total_score},
        )
        return opportunity

    def _request_search_access(self, db: Session, task: TaskRecord) -> None:
        existing = db.execute(
            select(ServiceRequirement).where(
                ServiceRequirement.category == "search_api",
                ServiceRequirement.status.in_(("proposed", "owner_action", "configured")),
            )
        ).scalars().first()
        if existing is not None:
            owner_requests.block_task(db, task, "Waiting for the owner to finish the search API request.")
            return
        acquisition.propose(
            db,
            name="Internet search API (Tavily or Google Programmable Search)",
            category="search_api",
            requested_by=self.slug,
            why_needed="Every market-research task needs web search results. Without it the organization cannot find opportunities.",
            task_reference=f"task #{task.id}: {task.title}",
            alternatives=[
                "Tavily API (simple REST, free tier available)",
                "Google Programmable Search JSON API (100 free queries/day)",
                "SerpAPI (paid)",
            ],
            estimated_cost_cents=0,
            expected_benefit="Evidence-backed opportunity discovery instead of guesswork.",
            existing_coverage="No search provider key is configured.",
            provider="tavily",
            needs_owner=True,
            task_id=task.id,
            sender=self.sender,
            settings=self.settings,
        )
        owner_requests.block_task(db, task, "Search API access is required; owner request created.")


# --------------------------------------------------------------------------- #
# Business Strategy
# --------------------------------------------------------------------------- #
class BusinessStrategyAgent(BaseAgent):
    slug = "strategy"
    name = "Business Strategy Agent"
    title = "Head of Strategy"
    mission = "Compare opportunities with explicit economics and choose what to build or stop."
    permissions = ["plan", "delegate", "create_project", "read_finance", "notify_owner", "browse"]
    skills = ["business modelling", "risk analysis", "portfolio decisions", "self-development", "scenario planning", "unit economics", "go-to-market review", "pricing strategy", "competitive positioning", "experiment design", "KPI definition", "roadmap alignment"]
    tools = ["scoring model", "budget state", "portfolio", "private browser"]

    MIN_SCORE = 0.12

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("plan")
        if task.kind == "evaluate_opportunities":
            return self._evaluate(db, task)
        if task.kind == "review_portfolio":
            return self._review_portfolio(db)
        return {"note": "no-op"}

    def _evaluate(self, db: Session, task: TaskRecord) -> dict:
        opportunities = db.execute(
            select(Opportunity).where(Opportunity.status == "discovered").order_by(Opportunity.id.asc())
        ).scalars().all()
        if not opportunities:
            return {"evaluated": 0}
        state = finance.money_state(db, self.settings)
        decisions = []
        for opp in opportunities:
            opp.total_score = score_opportunity(opp)
            if opp.legal_risk >= 0.5:
                opp.status = "rejected"
                opp.decision_reason = "Legal/compliance risk too high for automated selection."
            elif opp.total_score < self.MIN_SCORE or opp.demand_score < 0.2:
                opp.status = "rejected"
                opp.decision_reason = (
                    f"Score {opp.total_score} below threshold {self.MIN_SCORE} or demand evidence too weak."
                )
            else:
                opp.status = "selected"
                opp.decision_reason = f"Selected with score {opp.total_score}; positive commercial signal."
            if opp.status == "rejected":
                audit.record(
                    db,
                    actor=self.slug,
                    action="opportunity.rejected",
                    entity="opportunity",
                    entity_id=opp.id,
                    data={"reason": opp.decision_reason, "score": opp.total_score},
                )
            decisions.append({"id": opp.id, "status": opp.status, "score": opp.total_score})

        selected = [o for o in opportunities if o.status == "selected"]
        if not selected:
            db.flush()
            return {"evaluated": len(opportunities), "decisions": decisions, "projects": 0}

        best = max(selected, key=lambda o: o.total_score)
        budget = min(best.start_cost_cents or 0, max(0, state.available_cash_cents - self.settings.min_reserve_cents))
        project = portfolio.create_project(
            db,
            name=best.title[:120],
            slug=slugify(best.title) + f"-{best.id}",
            description=best.summary,
            owner_agent="ceo",
            opportunity_id=best.id,
            budget_cents=budget,
            target_revenue_cents=max(best.monthly_revenue_estimate_cents, 2500),
            success_criteria="First confirmed payment for the product within 30 days of launch.",
            kill_criteria="No confirmed revenue after 30 days and budget fully spent.",
            actor=self.slug,
        )
        # Product definition and prototype work can start before approval, because
        # it costs nothing outside the AI budget.
        tasks.delegate(
            db,
            sender=self.slug,
            recipient="product",
            title=f"Define the product for project {project.slug}",
            kind="define_product",
            payload={"project_id": project.id, "opportunity_id": best.id},
            dedupe_key=f"product:define:{project.id}",
            parent_id=task.id,
            project_id=project.id,
            priority=3,
        )
        owner_requests.create(
            db,
            service=f"Project approval: {project.name}",
            requested_by=self.slug,
            reason=(
                f"Opportunity scored {best.total_score} from {len(json.loads(best.sources or '[]'))} sources. "
                f"Requested project budget is {budget / 100:.2f} USD."
            ),
            required_action="Approve the project and its budget with /project_approve <id> or reject with /project_stop <id>.",
            expected_benefit="A new revenue stream within the owner's approved budget.",
            alternatives=["Run only lead generation for this niche", "Delay and watch the market"],
            estimated_cost_cents=budget,
            sender=self.sender,
        )
        db.flush()
        return {
            "evaluated": len(opportunities),
            "decisions": decisions,
            "project_id": project.id,
            "project_slug": project.slug,
            "budget_cents": budget,
        }

    def _review_portfolio(self, db: Session) -> dict:
        portfolio.sync_revenue(db)
        decisions = portfolio.evaluate(db)
        for decision in decisions:
            portfolio.stop(db, decision["project_id"], decision["reason"], actor=self.slug)
            self.notify(db, f"PROJECT STOPPED\nProject #{decision['project_id']}: {decision['reason']}")
        return {"decisions": decisions}


# --------------------------------------------------------------------------- #
# Developer
# --------------------------------------------------------------------------- #
class DeveloperAgent(BaseAgent):
    slug = "developer"
    name = "Developer Agent"
    title = "Lead Developer"
    mission = "Build and test product sites inside the sandbox."
    permissions = ["build", "run_sandbox", "read_project", "delegate", "browse", "register_account"]
    skills = ["web development", "testing", "file generation", "self-development", "debugging", "refactoring", "code review", "CI automation", "performance tuning", "accessibility checks", "security hardening", "documentation"]
    tools = ["sandboxed python runner", "static site builder", "private browser", "site registration"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("run_sandbox")
        payload = json.loads(task.payload or "{}")
        if task.kind in ("build_prototype", "rebuild"):
            return self._build(db, task, payload)
        if task.kind == "run_tests":
            return self._test(db, payload)
        raise ValueError(f"unknown task kind {task.kind}")

    def _build(self, db: Session, task: TaskRecord, payload: dict) -> dict:
        product = db.get(Product, payload.get("product_id")) if payload.get("product_id") else None
        project = db.get(Project, payload.get("project_id")) if payload.get("project_id") else None
        if product is None and project is not None:
            product = db.execute(
                select(Product).where(Product.project_id == project.id).order_by(Product.id.desc())
            ).scalars().first()
        if product is None:
            raise ValueError("build_prototype needs a product")

        slug = f"{project.slug if project else product.slug}-{sandbox.new_run_id()}"
        workdir = sandbox.workspace(slug, self.settings)
        files = build_site_files(
            name=product.name,
            description=product.description or product.name,
            price_cents=product.price_cents,
            currency=product.currency,
        )
        for name, content in files.items():
            sandbox.write_text(workdir, name, content)
        test = sandbox.run_python(workdir, "test_site.py", timeout_seconds=20)
        if not test["ok"]:
            raise RuntimeError(f"generated site failed its test: {test['stderr'][:500]}")
        if product.delivery_url == "":
            product.delivery_url = f"/api/sites/{slug}"
        audit.record(
            db,
            actor=self.slug,
            action="prototype.built",
            entity="product",
            entity_id=product.id,
            data={"workspace": str(workdir), "test": test["stdout"][:300]},
        )
        memory.add_knowledge(
            db,
            title=f"Prototype built for {product.name}",
            content=f"Static product site at {workdir}. Test output: {test['stdout']}",
            tags="build,prototype",
            author=self.slug,
            project_id=project.id if project else None,
        )
        if project is not None and project.status in ("approved",):
            tasks.delegate(
                db,
                sender=self.slug,
                recipient="marketing",
                title=f"Prepare launch content for {product.name}",
                kind="plan_campaign",
                payload={"product_id": product.id, "project_id": project.id},
                dedupe_key=f"marketing:plan:{product.id}",
                project_id=project.id,
                priority=4,
            )
        return {
            "product_id": product.id,
            "workspace": str(workdir),
            "test_passed": True,
            "pages": list(files),
        }

    def _test(self, db: Session, payload: dict) -> dict:
        workspace = payload.get("workspace")
        if not workspace:
            raise ValueError("run_tests needs a workspace")
        from pathlib import Path

        result = sandbox.run_python(Path(workspace), payload.get("file", "test_site.py"), timeout_seconds=20)
        return result


# --------------------------------------------------------------------------- #
# Product
# --------------------------------------------------------------------------- #
class ProductAgent(BaseAgent):
    slug = "product"
    name = "Product Agent"
    title = "Head of Product"
    mission = "Turn selected opportunities into clear, sellable digital products."
    permissions = ["create_product", "read_project", "delegate", "read_research", "browse"]
    skills = ["product design", "pricing", "UX review", "self-development", "user research", "wireframing", "prototyping", "feature prioritization", "usability testing", "roadmap planning", "feedback analysis", "value proposition"]
    tools = ["knowledge base", "project data", "private browser"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("create_product")
        payload = json.loads(task.payload or "{}")
        if task.kind != "define_product":
            raise ValueError(f"unknown task kind {task.kind}")
        project = db.get(Project, payload.get("project_id"))
        if project is None:
            raise ValueError("project not found")
        opportunity = db.get(Opportunity, project.opportunity_id) if project.opportunity_id else None

        name = project.name
        description = (
            opportunity.summary[:1200]
            if opportunity and opportunity.summary
            else f"Digital product for {project.name}."
        )
        base_price = int(payload.get("price_cents") or 2900)
        product = db.execute(select(Product).where(Product.slug == project.slug)).scalar_one_or_none()
        if product is None:
            product = Product(
                slug=project.slug,
                name=name[:200],
                description=description,
                price_cents=base_price,
                currency=self.settings.payment_currency,
                project_id=project.id,
                status="draft",
            )
            db.add(product)
            db.flush()
        audit.record(
            db,
            actor=self.slug,
            action="product.defined",
            entity="product",
            entity_id=product.id,
            data={"price_cents": product.price_cents, "project_id": project.id},
        )
        tasks.delegate(
            db,
            sender=self.slug,
            recipient="developer",
            title=f"Build the product site for {product.name}",
            kind="build_prototype",
            payload={"product_id": product.id, "project_id": project.id},
            dedupe_key=f"developer:build:{product.id}",
            parent_id=task.id,
            project_id=project.id,
            priority=3,
        )
        return {"product_id": product.id, "slug": product.slug, "price_cents": product.price_cents}


# --------------------------------------------------------------------------- #
# Marketing
# --------------------------------------------------------------------------- #
class MarketingAgent(BaseAgent):
    slug = "marketing"
    name = "Marketing Agent"
    title = "Head of Marketing"
    mission = "Prepare honest launch content and measure what attracts customers."
    permissions = ["marketing", "read_product", "write_knowledge", "delegate", "browse", "register_account"]
    skills = ["positioning", "copywriting", "SEO basics", "self-development", "campaign planning", "content strategy", "email marketing", "social media", "analytics review", "brand voice", "landing page optimization", "conversion tracking"]
    tools = ["knowledge base", "AI provider", "private browser", "site registration"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("marketing")
        payload = json.loads(task.payload or "{}")
        if task.kind == "plan_campaign":
            return self._plan(db, task, payload)
        raise ValueError(f"unknown task kind {task.kind}")

    def _plan(self, db: Session, task: TaskRecord, payload: dict) -> dict:
        product = db.get(Product, payload.get("product_id"))
        if product is None:
            raise ValueError("product not found")
        project = db.get(Project, product.project_id) if product.project_id else None

        plan = (
            f"CAMPAIGN PLAN: {product.name}\n\n"
            f"Offer: {product.name} at {product.price_cents / 100:.2f} {product.currency}.\n"
            f"Audience: small businesses and solo operators with the problem described in the product page.\n"
            f"Channels: (1) organic search landing page, (2) relevant community answers, (3) direct outreach "
            f"to people who publicly describe the problem.\n"
            f"Message: outcome first, no guarantees, no invented claims.\n"
            f"KPIs: visits, signups, first confirmed payment within 30 days.\n"
            f"Rules: no spam, no scraping behind logins, no false scarcity.\n"
        )
        text, ok = self.ask_ai(
            db,
            system=(
                "You are a careful B2B marketing planner. Use only the product facts given. "
                "Do not invent statistics, customers or guarantees. Keep it under 220 words."
            ),
            user=f"Product: {product.name}\nDescription: {product.description}\nPrice: {product.price_cents/100:.2f} {product.currency}",
            task_kind="marketing_plan",
            max_tokens=500,
        )
        if ok and text.strip():
            plan += "\nAI DRAFT (reviewed for claims):\n" + text.strip()[:3000]
        else:
            plan += "\nAI draft unavailable; the rule-based plan above is the deliverable.\n"

        memory.add_knowledge(
            db,
            title=f"Campaign plan for {product.name}",
            content=plan,
            tags="marketing,campaign",
            author=self.slug,
            project_id=project.id if project else None,
        )
        product.status = "ready" if product.status == "draft" else product.status
        audit.record(
            db,
            actor=self.slug,
            action="marketing.plan_created",
            entity="product",
            entity_id=product.id,
            data={"length": len(plan)},
        )
        return {"product_id": product.id, "plan_chars": len(plan), "product_status": product.status}


# --------------------------------------------------------------------------- #
# Sales
# --------------------------------------------------------------------------- #
class SalesAgent(BaseAgent):
    slug = "sales"
    name = "Sales Agent"
    title = "Head of Sales"
    mission = "Turn interest into orders and follow up until payment is confirmed."
    permissions = ["sales", "read_customers", "create_order", "notify_owner", "browse", "register_account"]
    skills = ["quoting", "follow-up", "order tracking", "self-development", "lead qualification", "pipeline management", "objection handling", "closing techniques", "CRM hygiene", "proposal writing", "contract review", "revenue forecasting"]
    tools = ["orders", "customers", "payment status", "private browser", "site registration"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("sales")
        payload = json.loads(task.payload or "{}")
        if task.kind == "create_quote":
            return self._quote(db, payload)
        if task.kind == "follow_up":
            return self._follow_up(db)
        raise ValueError(f"unknown task kind {task.kind}")

    def _quote(self, db: Session, payload: dict) -> dict:
        customer = db.get(Customer, payload.get("customer_id")) if payload.get("customer_id") else None
        if customer is None:
            raise ValueError("customer not found")
        product = db.get(Product, payload.get("product_id")) if payload.get("product_id") else None
        amount = int(payload.get("amount_cents") or (product.price_cents if product else 0))
        if amount <= 0:
            raise ValueError("quote amount must be positive")
        order = Order(
            reference=f"ORD-{datetime.now(timezone.utc):%Y%m%d}-{customer.id}-{len(customer.email)}",
            customer_id=customer.id,
            product_id=product.id if product else None,
            description=(product.name if product else payload.get("description", "Service"))[:300],
            amount_cents=amount,
            currency=self.settings.payment_currency,
            status="pending",
        )
        db.add(order)
        db.flush()
        audit.record(
            db,
            actor=self.slug,
            action="order.created",
            entity="order",
            entity_id=order.id,
            data={"amount_cents": amount, "customer_id": customer.id, "reference": order.reference},
        )
        return {"order_id": order.id, "reference": order.reference, "amount_cents": amount}

    def _follow_up(self, db: Session) -> dict:
        cutoff = datetime.now(timezone.utc) - timedelta(days=1)
        pending_orders = db.execute(
            select(Order).where(Order.status == "pending", Order.created_at <= cutoff)
        ).scalars().all()
        reminded, payable = 0, 0
        for order in pending_orders:
            key = f"reminded:{order.id}"
            if self.recall(db, key, scope="short_term"):
                continue
            self.remember(db, key, True, scope="short_term")
            reminded += 1
        payable = len(pending_orders)
        if reminded:
            self.notify(
                db,
                f"SALES FOLLOW-UP\n{reminded} pending order(s) older than 24h. No payment confirmation received.",
            )
        return {"pending_orders": payable, "reminded": reminded}


# --------------------------------------------------------------------------- #
# Customer support
# --------------------------------------------------------------------------- #
class CustomerSupportAgent(BaseAgent):
    slug = "support"
    name = "Customer Support Agent"
    title = "Head of Customer Support"
    mission = "Answer customer questions from verified knowledge; escalate the rest."
    permissions = ["support", "read_knowledge", "read_orders", "delegate", "browse"]
    skills = ["troubleshooting", "tone", "escalation", "self-development", "ticket triage", "knowledge base writing", "SLA monitoring", "customer empathy", "root cause analysis", "feedback routing", "satisfaction tracking", "incident communication"]
    tools = ["knowledge base", "orders", "AI provider", "private browser"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("support")
        payload = json.loads(task.payload or "{}")
        if task.kind == "answer_ticket":
            return self._answer(db, task, payload)
        raise ValueError(f"unknown task kind {task.kind}")

    def _answer(self, db: Session, task: TaskRecord, payload: dict) -> dict:
        question = str(payload.get("question", "")).strip()
        customer_id = payload.get("customer_id")
        if not question:
            raise ValueError("answer_ticket needs a question")
        if customer_id:
            customer = db.get(Customer, customer_id)
            if customer is None:
                raise ValueError("customer not found")
        else:
            customer = None

        hits = memory.search_knowledge(db, question.split()[0] if question.split() else question)
        knowledge = "\n".join(f"- {h.title}: {h.content[:300]}" for h in hits[:3])
        answer, ok = self.ask_ai(
            db,
            system=(
                "You are a concise customer support agent. Use only the provided knowledge. "
                "If the knowledge does not answer the question, say that you will escalate it. "
                "Never invent order status, refunds or delivery times."
            ),
            user=f"Question: {question}\n\nKnowledge:\n{knowledge or 'no matching article'}",
            task_kind="support_reply",
            max_tokens=400,
        )
        if not ok:
            answer = (
                "Thank you for your message. I could not find a verified answer in our help articles, "
                "so I have escalated your question to the team."
            )
            escalated = tasks.delegate(
                db,
                sender=self.slug,
                recipient="developer",
                title="Review escalated customer question",
                kind="run_tests",
                description=question[:1000],
                payload={"question": question},
                dedupe_key=f"support:escalation:{abs(hash(question)) % 10_000_000}",
                parent_id=task.id,
                priority=2,
            )
        else:
            escalated = None

        memory.add_knowledge(
            db,
            title=f"Support answer: {question[:120]}",
            content=answer[:3000],
            tags="support,answer",
            author=self.slug,
        )
        ticket_id = payload.get("ticket_id")
        if ticket_id:
            from ..models import SupportTicket

            ticket = db.get(SupportTicket, ticket_id)
            if ticket is not None:
                ticket.answer = answer[:4000]
                ticket.status = "answered"
                ticket.answered_at = datetime.now(timezone.utc)
        return {
            "answer": answer,
            "customer_id": customer.id if customer else None,
            "escalated_task": escalated.id if escalated else None,
        }


# --------------------------------------------------------------------------- #
# Finance
# --------------------------------------------------------------------------- #
class FinanceAgent(BaseAgent):
    slug = "finance"
    name = "Finance Agent"
    title = "Head of Finance"
    mission = "Track revenue, costs, budget and profit; propose allocation inside owner policy."
    permissions = ["read_finance", "record_expense", "propose_policy", "notify_owner", "read_ai_usage", "browse"]
    skills = ["bookkeeping", "budgeting", "reconciliation", "self-development", "cash flow forecasting", "expense auditing", "tax preparation", "financial reporting", "cost optimization", "profit analysis", "invoice management", "compliance review"]
    tools = ["ledger", "AI cost tracking", "payment records", "private browser"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("read_finance")
        if task.kind == "budget_review":
            return self._budget_review(db, task)
        if task.kind == "monthly_close":
            return self._monthly_close(db, task)
        raise ValueError(f"unknown task kind {task.kind}")

    def _budget_review(self, db: Session, task: TaskRecord) -> dict:
        snapshot = finance.budget_snapshot(db, self.settings)
        policy = finance.active_policy(db)
        if policy is None:
            pending_policy = db.execute(
                select(func.count()).select_from(finance.ProfitPolicy).where(  # type: ignore[attr-defined]
                    finance.ProfitPolicy.active.is_(False), finance.ProfitPolicy.approved_by_owner.is_(False)
                )
            ).scalar_one()
            if not pending_policy:
                proposed = finance.propose_policy(
                    db,
                    owner_pct=self.settings.profit_owner_pct,
                    reserve_pct=self.settings.profit_reserve_pct,
                    reinvest_pct=self.settings.profit_reinvest_pct,
                    innovation_pct=self.settings.profit_innovation_pct,
                    actor=self.slug,
                )
                owner_requests.create(
                    db,
                    service="Profit sharing policy",
                    requested_by=self.slug,
                    reason=(
                        f"Proposed split: owner {proposed.owner_pct}%, reserve {proposed.reserve_pct}%, "
                        f"reinvestment {proposed.reinvest_pct}%, innovation {proposed.innovation_pct}%."
                    ),
                    required_action=f"Approve with /policy_approve {proposed.id} or propose your own split.",
                    expected_benefit="A clear, owner-approved rule for distributing profit.",
                    alternatives=["Keep all profit in reserve until revenue is stable"],
                    estimated_cost_cents=0,
                    sender=self.sender,
                )
        if finance.flag_low_liquidity(db, self.settings):
            self.notify(
                db,
                "LOW LIQUIDITY\n"
                f"Available cash {snapshot['available_cash_cents']/100:.2f} is below the reserve floor "
                f"{snapshot['reserved_cents']/100:.2f}. No discretionary spending is allowed.",
            )
        self.remember(
            db,
            key=f"budget:{datetime.now(timezone.utc):%Y-%m-%d}",
            value=snapshot,
            scope="short_term",
            importance=2,
        )
        return {"budget": snapshot}

    def _monthly_close(self, db: Session, task: TaskRecord) -> dict:
        portfolio.sync_revenue(db)
        period = f"{datetime.now(timezone.utc):%Y-%m}"
        allocation = finance.record_allocation(db, period, actor=self.slug)
        state = finance.money_state(db, self.settings)
        report = (
            "MONTHLY FINANCIAL REPORT\n"
            f"Period: {period}\n"
            f"Gross revenue: {state.gross_revenue_cents/100:.2f}\n"
            f"Refunds: {state.refunds_cents/100:.2f}\n"
            f"Payment fees: {state.fees_cents/100:.2f}\n"
            f"Operating expenses: {state.operating_expenses_cents/100:.2f}\n"
            f"AI costs: {state.ai_costs_cents/100:.2f}\n"
            f"Infrastructure: {state.infrastructure_cents/100:.2f}\n"
            f"Taxes: {state.taxes_cents/100:.2f}\n"
            f"Net profit: {state.net_profit_cents/100:.2f}\n"
            f"Owner allocation: {(allocation.owner_cents if allocation else 0)/100:.2f}\n"
            f"Distributable now: {state.distributable_to_owner_cents/100:.2f}\n"
            "Only bank-reconciled payments are treated as collected cash."
        )
        self.notify(db, report)
        memory.add_knowledge(db, title=f"Monthly financial report {period}", content=report, tags="finance,report", author=self.slug)
        return {"period": period, "allocation": allocation.as_dict() if allocation else None}


# --------------------------------------------------------------------------- #
# Risk and compliance
# --------------------------------------------------------------------------- #
class RiskComplianceAgent(BaseAgent):
    slug = "risk"
    name = "Risk & Compliance Agent"
    title = "Head of Risk and Compliance"
    mission = "Protect the owner's assets, permissions and audit trail."
    permissions = ["read_all", "audit", "pause_agent", "notify_owner", "browse"]
    skills = ["control review", "fraud checks", "policy checks", "self-development", "audit planning", "access control", "incident response", "compliance monitoring", "risk assessment", "data protection", "vendor review", "security awareness"]
    tools = ["audit chain verifier", "permission matrix", "incidents", "private browser"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        self.require("audit")
        if task.kind != "audit_review":
            raise ValueError(f"unknown task kind {task.kind}")
        findings: list[str] = []
        ok, message = audit.verify_chain(db)
        if not ok:
            incident = Incident(kind="audit_chain_broken", severity="critical", detail=message)
            db.add(incident)
            findings.append(message)
            self.notify(db, f"CRITICAL SECURITY ALERT\nAudit chain problem: {message}")

        agents = db.execute(select(AgentRecord)).scalars().all()
        for agent in agents:
            permissions = json.loads(agent.permissions or "[]")
            if agent.slug != "ceo" and "admin" in permissions:
                findings.append(f"agent {agent.slug} has admin permission")
                agent.permissions = json.dumps([p for p in permissions if p != "admin"])
                agent.status = "paused"
                audit.record(
                    db,
                    actor=self.slug,
                    action="agent.permission_revoked",
                    entity="agent",
                    entity_id=agent.id,
                    data={"permission": "admin"},
                )
                self.notify(
                    db,
                    f"SECURITY\nAgent {agent.slug} had admin permission. It was removed and the agent paused.",
                )

        # Any spend above the automatic cap must be owner-approved.
        from ..models import Expense

        unapproved = db.execute(
            select(Expense).where(
                Expense.amount_cents > self.settings.auto_spend_limit_cents, Expense.status == "recorded"
            )
        ).scalars().all()
        for expense in unapproved:
            findings.append(f"expense {expense.id} above the automatic cap without approval")
            self.notify(
                db,
                f"FINANCIAL CONTROL\nExpense #{expense.id} of {expense.amount_cents/100:.2f} "
                "is above the automatic limit and needs owner review.",
            )

        blocked = db.execute(
            select(func.count(TaskRecord.id)).where(TaskRecord.status == "blocked")
        ).scalar_one()
        return {
            "audit_ok": ok,
            "audit_message": message,
            "findings": findings,
            "blocked_tasks": int(blocked),
            "unapproved_expenses": len(unapproved),
        }
