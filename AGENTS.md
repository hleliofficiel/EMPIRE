# Project rules for AUTONOMOUS AI EMPIRE

These rules apply to every change in this repository.

## Language

- The primary language is **English**. English text is the source of truth.
- The dashboard, store, customer portal and the Telegram owner bot must support:
  English (`en`), Arabic (`ar`), French (`fr`), German (`de`), Turkish (`tr`),
  Chinese (`zh`), Russian (`ru`) and Spanish (`es`).
- Add a new language by adding `frontend/lib/locales/<code>.js` and registering
  it in `frontend/lib/i18n.js`, and by adding the language to
  `backend/app/services/i18n.py`.
- Frontend strings use `useI18n().t("key")`. Do not hard-code visible text in
  pages. Arabic is right-to-left; all other languages are left-to-right.
- Backend Telegram replies use `tr(lang, key)`. The owner language is set with
  `/language <code>` and stored in the settings table as `owner_language`.
  English is the default when nothing is set.
- New keys must be added to every locale file at the same time.
- Documentation is in English only. Update the existing page for a topic
  instead of copying the same text into another page.

## Commits

- Author and committer: `hleliofficiel <229971453+hleliofficiel@users.noreply.github.com>`.
- Do not add "Generated with" lines or "Co-Authored-By" trailers to commit messages.

## Secrets and money

- Never put API keys or passwords in code, commits or docs. Use environment variables.
- Never let agents change the reserve floor, spend limit, profit policy or owner privileges.
- Do not invent market data. Missing providers create owner requests.
- Agent website signup needs owner approval unless the domain is in
  `BROWSER_ALLOWED_DOMAINS`. Never enter payment data. Never log, audit or
  return account passwords; store them with `services/secrets_vault.py`.

## Checks

```bash
cd backend && .venv/bin/python -m pytest -q
cd frontend && npm run build
```
