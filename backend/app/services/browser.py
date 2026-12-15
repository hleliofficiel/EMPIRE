"""Private browser for every agent and owner-approved website registration.

Each agent has its own persistent browser profile directory under
``DATA_DIR/browser/<agent>``. Cookies and storage never mix between agents.

Engines:
* ``PlaywrightEngine`` (Chromium) when Playwright and its Chromium build are
  installed. It can read pages, take screenshots and fill signup forms.
* ``HttpEngine`` fallback. It reads public pages through the safe fetcher
  (SSRF protection, robots.txt, size cap). It cannot sign up.

Safety rules:
* Only public http(s) URLs are allowed.
* A new site needs owner approval unless its domain is in
  ``BROWSER_ALLOWED_DOMAINS``. The agent creates an owner request and the task
  waits. After approval the same task resumes and completes the signup.
* Signup never enters payment data. If a site asks for email confirmation,
  CAPTCHA or another human check, the account waits for the owner.
* Passwords are random per account, encrypted at rest and never logged,
  audited or returned in replies.
"""
from __future__ import annotations

import re
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..logging_setup import get_logger
from ..models import BrowserActivity, BrowserProfile, OwnerRequest, WebAccount
from . import audit, memory, owner_requests, research, secrets_vault
from .notifications import Sender

log = get_logger(__name__)

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
MAX_TEXT_CHARS = 12_000
VERIFY_WORDS = (
    "captcha",
    "verify your email",
    "verification email",
    "confirm your email",
    "check your inbox",
    "check your email",
    "are you human",
    "recaptcha",
    "hcaptcha",
)


class BrowserError(ValueError):
    pass


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def normalize_site(url_or_domain: str) -> str:
    raw = (url_or_domain or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    return (urlparse(raw).hostname or "").lower()


def allowed_domains(settings: Settings | None = None) -> list[str]:
    settings = settings or get_settings()
    return [d.strip().lower().lstrip(".") for d in settings.browser_allowed_domains.split(",") if d.strip()]


def is_domain_allowed(url: str, settings: Settings | None = None) -> bool:
    host = normalize_site(url)
    if not host:
        return False
    for domain in allowed_domains(settings):
        if host == domain or host.endswith("." + domain):
            return True
    return False


def _chromium_path() -> Path | None:
    import os

    base_env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    base = Path(base_env) if base_env else Path.home() / ".cache" / "ms-playwright"
    if not base.exists():
        return None
    for pattern in ("chromium-*/chrome-linux/chrome", "chromium-*/chrome-linux64/chrome"):
        for candidate in base.glob(pattern):
            if candidate.exists():
                return candidate
    return None


def engine_status(settings: Settings | None = None) -> dict:
    """Report which browser engine is usable without launching a browser."""
    settings = settings or get_settings()
    chromium = _chromium_path()
    playwright = False
    if chromium is not None:
        try:
            import playwright.sync_api  # noqa: F401

            playwright = True
        except Exception:
            playwright = False
    if not settings.browser_enabled:
        engine = "disabled"
    elif playwright:
        engine = "playwright"
    else:
        engine = "http"
    return {
        "engine": engine,
        "can_register": engine == "playwright",
        "chromium_installed": chromium is not None,
        "enabled": settings.browser_enabled,
    }


# --------------------------------------------------------------------------- #
# Engines
# --------------------------------------------------------------------------- #
class Engine(Protocol):
    name: str
    can_register: bool

    def read(self, url: str) -> dict: ...

    def screenshot(self, url: str, path: Path) -> dict: ...

    def signup(self, url: str, fields: dict[str, str]) -> dict: ...


class HttpEngine:
    """Read-only fallback that uses the safe research fetcher."""

    name = "http"
    can_register = False

    def __init__(self, settings: Settings):
        self.settings = settings

    def read(self, url: str) -> dict:
        page = research.fetch_page(url, self.settings)
        if page.get("error"):
            return {"ok": False, "error": page["error"]}
        return {"ok": True, "title": "", "text": page.get("text", ""), "final_url": url}

    def screenshot(self, url: str, path: Path) -> dict:
        return {"ok": False, "error": "screenshots need the Playwright Chromium engine"}

    def signup(self, url: str, fields: dict[str, str]) -> dict:
        return {"ok": False, "status": "failed", "error": "signup needs the Playwright Chromium engine"}


class PlaywrightEngine:
    """Headless Chromium with an isolated persistent profile per agent."""

    name = "playwright"
    can_register = True

    def __init__(self, profile_dir: Path, settings: Settings):
        self.profile_dir = profile_dir
        self.settings = settings

    def _open(self):
        from playwright.sync_api import sync_playwright

        manager = sync_playwright()
        playwright = manager.start()
        context = playwright.chromium.launch_persistent_context(
            str(self.profile_dir),
            headless=self.settings.browser_headless,
            user_agent=self.settings.browser_user_agent,
            viewport={"width": 1280, "height": 800},
            accept_downloads=False,
        )
        page = context.pages[0] if context.pages else context.new_page()
        timeout_ms = self.settings.browser_timeout_seconds * 1000
        page.set_default_timeout(timeout_ms)
        return manager, playwright, context, page

    def _close(self, manager, context) -> None:
        try:
            context.close()
        except Exception:
            pass
        try:
            manager.__exit__(None, None, None)
        except Exception:
            pass

    def read(self, url: str) -> dict:
        manager, _playwright, context, page = self._open()
        try:
            response = page.goto(url, wait_until="domcontentloaded")
            status = response.status if response is not None else 0
            if status >= 400:
                return {"ok": False, "error": f"HTTP {status}"}
            title = page.title() or ""
            text = (page.inner_text("body") or "")[:MAX_TEXT_CHARS]
            return {"ok": True, "title": title[:300], "text": text, "final_url": page.url}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:300]}
        finally:
            self._close(manager, context)

    def screenshot(self, url: str, path: Path) -> dict:
        manager, _playwright, context, page = self._open()
        try:
            page.goto(url, wait_until="domcontentloaded")
            path.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(path), full_page=False)
            return {"ok": True, "path": str(path)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:300]}
        finally:
            self._close(manager, context)

    @staticmethod
    def _fill(page, name: str, value: str) -> bool:
        selectors = {
            "email": [
                'input[type="email"]',
                'input[name*="email" i]',
                'input[id*="email" i]',
                'input[autocomplete="email"]',
            ],
            "username": [
                'input[name*="user" i]',
                'input[id*="user" i]',
                'input[name*="login" i]',
                'input[autocomplete="username"]',
                'input[type="text"]',
            ],
            "password": [
                'input[type="password"]',
                'input[name*="password" i]',
                'input[autocomplete="new-password"]',
            ],
        }.get(name, [name])
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                if locator.count() and locator.is_visible():
                    locator.fill(value)
                    return True
            except Exception:
                continue
        return False

    def signup(self, url: str, fields: dict[str, str]) -> dict:
        manager, _playwright, context, page = self._open()
        try:
            page.goto(url, wait_until="domcontentloaded")
            email_filled = self._fill(page, "email", fields["email"])
            user_filled = self._fill(page, "username", fields["username"])
            pass_filled = self._fill(page, "password", fields["password"])
            if not (email_filled and pass_filled):
                return {
                    "ok": False,
                    "status": "failed",
                    "error": "no signup form with email and password fields was found",
                }
            before_url = page.url
            submitted = False
            for selector in (
                'button[type="submit"]',
                'input[type="submit"]',
                'button:has-text("Sign up")',
                'button:has-text("Register")',
                'button:has-text("Create account")',
                'button:has-text("Join")',
            ):
                button = page.locator(selector).first
                try:
                    if button.count() and button.is_visible():
                        button.click()
                        submitted = True
                        break
                except Exception:
                    continue
            if not submitted:
                try:
                    page.keyboard.press("Enter")
                    submitted = True
                except Exception:
                    pass
            page.wait_for_timeout(2500)
            text = ((page.inner_text("body") or "") + " " + (page.title() or "")).lower()
            verification = any(word in text for word in VERIFY_WORDS)
            if verification:
                return {
                    "ok": True,
                    "status": "verification_required",
                    "detail": "the site asks for email confirmation or a human check",
                    "final_url": page.url,
                }
            changed = page.url != before_url
            if changed and "error" not in text and "already exists" not in text:
                return {
                    "ok": True,
                    "status": "active",
                    "detail": "account created and session opened",
                    "final_url": page.url,
                }
            return {
                "ok": False,
                "status": "failed",
                "error": "the signup form did not confirm account creation",
            }
        except Exception as exc:
            return {"ok": False, "status": "failed", "error": str(exc)[:300]}
        finally:
            self._close(manager, context)


def get_engine(slug: str, settings: Settings | None = None) -> Engine:
    """Return the best engine for an agent. Tests can monkeypatch this."""
    settings = settings or get_settings()
    if settings.browser_enabled and _chromium_path() is not None:
        try:
            import playwright.sync_api  # noqa: F401

            profile = (Path(settings.data_dir) / "browser" / slug).resolve()
            profile.mkdir(parents=True, exist_ok=True)
            return PlaywrightEngine(profile, settings)
        except Exception:
            pass
    return HttpEngine(settings)


# --------------------------------------------------------------------------- #
# Agent browser
# --------------------------------------------------------------------------- #
class AgentBrowser:
    def __init__(self, slug: str, settings: Settings | None = None, engine: Engine | None = None):
        if not SLUG_RE.match(slug):
            raise BrowserError("invalid agent slug")
        self.slug = slug
        self.settings = settings or get_settings()
        self._engine = engine

    @property
    def profile_dir(self) -> Path:
        root = (Path(self.settings.data_dir) / "browser").resolve()
        path = (root / self.slug).resolve()
        if root not in path.parents:
            raise BrowserError("profile path escapes the browser root")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = get_engine(self.slug, self.settings)
        return self._engine

    def ensure_profile(self, db: Session) -> BrowserProfile:
        row = db.execute(
            select(BrowserProfile).where(BrowserProfile.agent_slug == self.slug)
        ).scalar_one_or_none()
        if row is None:
            row = BrowserProfile(agent_slug=self.slug, status="ready", engine=self.engine().name)
            db.add(row)
            db.flush()
        return row

    def _check_url(self, url: str) -> None:
        if not self.settings.browser_enabled:
            raise BrowserError("the browser is disabled")
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise BrowserError("blocked: only public http(s) URLs are allowed")
        if not research._is_public_url(url):
            raise BrowserError("blocked: non-public or invalid URL")

    def _record(
        self,
        db: Session,
        *,
        action: str,
        url: str,
        status: str,
        detail: str = "",
        screenshot_path: str = "",
    ) -> BrowserActivity:
        row = BrowserActivity(
            agent_slug=self.slug,
            action=action,
            url=url[:600],
            status=status,
            detail=detail[:1000],
            screenshot_path=screenshot_path[:600],
        )
        db.add(row)
        db.flush()
        return row

    # -- browsing ---------------------------------------------------------- #
    def visit(
        self,
        db: Session,
        url: str,
        *,
        purpose: str = "read",
        screenshot: bool = False,
    ) -> dict:
        try:
            self._check_url(url)
        except BrowserError as exc:
            self._record(db, action="read", url=url, status="blocked", detail=str(exc))
            return {"ok": False, "blocked": True, "error": str(exc)}

        profile = self.ensure_profile(db)
        engine = self.engine()
        profile.engine = engine.name
        result = engine.read(url)
        if not result.get("ok"):
            profile.last_url = url[:600]
            profile.last_used_at = datetime.now(timezone.utc)
            self._record(db, action="read", url=url, status="error", detail=str(result.get("error", "")))
            audit.record(
                db,
                actor=self.slug,
                action="browser.read",
                entity="browser",
                entity_id=profile.id,
                data={"url": url, "ok": False},
            )
            return {"ok": False, "bot_blocked": False, "error": str(result.get("error", "read failed")), "engine": engine.name}

        shot = ""
        if screenshot:
            shot_path = self.profile_dir / "screenshots" / f"{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}.png"
            shot_result = engine.screenshot(url, shot_path)
            if shot_result.get("ok"):
                try:
                    shot = str(shot_path.relative_to(Path(self.settings.data_dir).resolve()))
                except ValueError:
                    shot = str(shot_path)

        profile.last_url = str(result.get("final_url") or url)[:600]
        profile.last_used_at = datetime.now(timezone.utc)
        self._record(
            db,
            action="read",
            url=url,
            status="ok",
            detail=f"title={result.get('title', '')[:200]} chars={len(result.get('text') or '')}",
            screenshot_path=shot,
        )
        audit.record(
            db,
            actor=self.slug,
            action="browser.read",
            entity="browser",
            entity_id=profile.id,
            data={"url": url, "engine": engine.name, "ok": True},
        )
        memory.remember(
            db,
            self.slug,
            "browser:last",
            {"url": url, "title": result.get("title", ""), "purpose": purpose},
            scope="short_term",
        )
        return {
            "ok": True,
            "url": url,
            "final_url": str(result.get("final_url") or url),
            "title": str(result.get("title") or ""),
            "text": str(result.get("text") or ""),
            "engine": engine.name,
            "screenshot": shot,
        }

    # -- registration ------------------------------------------------------ #
    def _find_account(self, db: Session, site: str) -> WebAccount | None:
        return db.execute(
            select(WebAccount)
            .where(WebAccount.agent_slug == self.slug, WebAccount.site == site)
            .order_by(WebAccount.id.desc())
            .limit(1)
        ).scalar_one_or_none()

    def register(
        self,
        db: Session,
        *,
        url: str,
        purpose: str = "",
        sender: Sender | None = None,
        task=None,
        engine: Engine | None = None,
    ) -> dict:
        if engine is not None:
            self._engine = engine
        if not self.settings.browser_enabled:
            return {"ok": False, "blocked": True, "reason": "the browser is disabled"}
        try:
            self._check_url(url)
        except BrowserError as exc:
            return {"ok": False, "blocked": True, "reason": str(exc)}

        site = normalize_site(url)
        if not site:
            return {"ok": False, "blocked": True, "reason": "invalid site URL"}

        existing = self._find_account(db, site)
        if existing is not None and existing.status == "active":
            return {
                "ok": True,
                "existing": True,
                "account_id": existing.id,
                "site": site,
                "username": existing.username,
                "status": "active",
            }

        request: OwnerRequest | None = None
        if existing is not None and existing.owner_request_id:
            request = db.get(OwnerRequest, existing.owner_request_id)

        approved = existing is not None and request is not None and request.status == "completed"
        if not approved and not is_domain_allowed(url, self.settings):
            if existing is None or existing.status != "awaiting_owner":
                existing = existing or WebAccount(agent_slug=self.slug, site=site)
                existing.url = url[:600]
                existing.purpose = purpose[:500]
                existing.status = "awaiting_owner"
                db.add(existing)
                db.flush()
            if request is None or request.status != "pending":
                request = owner_requests.create(
                    db,
                    service=f"Website signup: {site}",
                    requested_by=self.slug,
                    reason=(
                        f"Agent '{self.slug}' needs an account on {site} for: {purpose or 'company operations'}. "
                        "The site is not in BROWSER_ALLOWED_DOMAINS."
                    ),
                    required_action=(
                        f"Approve with /owner_approve {{{{REF}}}} or reject with /owner_reject {{{{REF}}}}. "
                        "Approval lets the agent sign up with a generated email and password. "
                        "The agent never enters payment data."
                    ),
                    expected_benefit="An agent-owned account on a site that helps the business work faster.",
                    alternatives=["Keep the site blocked", "Add the domain to BROWSER_ALLOWED_DOMAINS"],
                    estimated_cost_cents=0,
                    task_id=task.id if task is not None else None,
                    sender=sender,
                )
                # Replace the placeholder with the real reference.
                request.required_action = request.required_action.replace("{{REF}}", request.reference)
                existing.owner_request_id = request.id
                db.flush()
            self._record(
                db,
                action="register",
                url=url,
                status="awaiting_owner",
                detail=f"owner request {request.reference}",
            )
            if task is not None:
                owner_requests.block_task(
                    db, task, f"Owner approval is required for signup on {site} ({request.reference})."
                )
            return {
                "ok": False,
                "blocked": True,
                "reason": f"Owner approval is required for signup on {site} (request {request.reference}).",
                "request_reference": request.reference,
            }

        if existing is not None and existing.status == "verification_required" and not approved:
            if task is not None:
                owner_requests.block_task(db, task, f"Owner must finish verification for {site}.")
            return {
                "ok": False,
                "blocked": True,
                "reason": f"The owner must finish email verification or a human check for {site}.",
            }

        engine_obj = self.engine()
        if not getattr(engine_obj, "can_register", False):
            if existing is None:
                existing = WebAccount(agent_slug=self.slug, site=site)
                existing.url = url[:600]
                existing.purpose = purpose[:500]
                existing.status = "blocked"
                db.add(existing)
                db.flush()
            self._record(db, action="register", url=url, status="blocked", detail="signup engine unavailable")
            if task is not None:
                owner_requests.block_task(
                    db,
                    task,
                    "Playwright Chromium is required for signup but it is not installed.",
                )
            return {
                "ok": False,
                "blocked": True,
                "reason": "Playwright Chromium is required for signup but it is not installed.",
            }

        if existing is None:
            existing = WebAccount(agent_slug=self.slug, site=site)
        existing.url = url[:600]
        existing.purpose = purpose[:500]
        existing.username = f"{self.slug}-empire-{secrets.token_hex(2)}"
        existing.email = f"{self.slug}.{secrets.token_hex(2)}@{self.settings.company_domain}"
        password = secrets.token_urlsafe(18)
        existing.password_secret = secrets_vault.encrypt(password)
        existing.status = "signup_running"
        db.add(existing)
        db.flush()

        result = engine_obj.signup(
            url, {"email": existing.email, "username": existing.username, "password": password}
        )
        status = str(result.get("status") or ("active" if result.get("ok") else "failed"))
        if result.get("ok") and status == "active":
            existing.status = "active"
            self._record(db, action="register", url=url, status="active", detail=f"account {existing.username}")
            audit.record(
                db,
                actor=self.slug,
                action="account.registered",
                entity="web_account",
                entity_id=existing.id,
                data={"site": site, "username": existing.username, "engine": engine_obj.name},
            )
            return {
                "ok": True,
                "account_id": existing.id,
                "site": site,
                "username": existing.username,
                "status": "active",
            }

        if result.get("ok") and status == "verification_required":
            existing.status = "verification_required"
            request = owner_requests.create(
                db,
                service=f"Finish signup verification: {site}",
                requested_by=self.slug,
                reason=(
                    f"The agent created the signup form on {site} but the site asks for email "
                    "confirmation or a human check."
                ),
                required_action="Open the site, complete the check, then approve this request to retry.",
                expected_benefit="A verified agent account on the site.",
                alternatives=["Use a different site", "Cancel the signup"],
                estimated_cost_cents=0,
                task_id=task.id if task is not None else None,
                sender=sender,
            )
            existing.owner_request_id = request.id
            db.flush()
            self._record(db, action="register", url=url, status="verification_required", detail=request.reference)
            if task is not None:
                owner_requests.block_task(db, task, f"Owner must finish verification for {site} ({request.reference}).")
            return {
                "ok": False,
                "blocked": True,
                "reason": f"The site requires email verification or a human check (request {request.reference}).",
                "request_reference": request.reference,
            }

        detail = str(result.get("error") or result.get("detail") or "signup failed")
        existing.status = "failed"
        self._record(db, action="register", url=url, status="failed", detail=detail)
        audit.record(
            db,
            actor=self.slug,
            action="account.registration_failed",
            entity="web_account",
            entity_id=existing.id,
            data={"site": site, "error": detail[:200]},
        )
        return {"ok": False, "blocked": False, "error": detail, "account_id": existing.id}


def profile_summary(db: Session, slug: str | None = None) -> list[dict]:
    stmt = select(BrowserProfile).order_by(BrowserProfile.id.asc())
    if slug:
        stmt = stmt.where(BrowserProfile.agent_slug == slug)
    rows = db.execute(stmt).scalars().all()
    summaries = []
    for row in rows:
        last = db.execute(
            select(BrowserActivity)
            .where(BrowserActivity.agent_slug == row.agent_slug)
            .order_by(BrowserActivity.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        summaries.append(
            {
                "agent": row.agent_slug,
                "status": row.status,
                "engine": row.engine,
                "last_url": row.last_url,
                "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
                "last_action": (
                    f"{last.action} {last.status} {last.url[:120]}" if last is not None else ""
                ),
            }
        )
    return summaries


def account_view(account: WebAccount) -> dict:
    """Public view of an account. The encrypted password is never included."""
    return {
        "id": account.id,
        "agent": account.agent_slug,
        "site": account.site,
        "url": account.url,
        "username": account.username,
        "email": account.email,
        "purpose": account.purpose,
        "status": account.status,
        "has_credentials": bool(account.password_secret),
        "owner_request_id": account.owner_request_id,
        "created_at": account.created_at.isoformat() if account.created_at else None,
    }
