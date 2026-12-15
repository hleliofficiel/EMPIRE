<div align="center">

# 🏛️ AUTONOMOUS AI EMPIRE

### شركة رقمية مستقلة تعمل 24/7 على سيرفرك

**عشرة وكلاء ذكاء اصطناعي يبحثون عن الفرص، يختارون المشاريع، يبنون المنتجات، يسوّقون ويبيعون، يديرون الميزانية والأرباح، ويرسلون لك التقارير على Telegram — وأنت المالك صاحب القرار النهائي.**

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](backend/requirements.txt)
[![Next.js](https://img.shields.io/badge/Next.js-14-black?logo=nextdotjs)](frontend/package.json)
[![Tests](https://img.shields.io/badge/tests-50%20passed-brightgreen)](docs/PHASES.md)
[![Languages](https://img.shields.io/badge/languages-8-informational)](#-اللغات)
[![Docker](https://img.shields.io/badge/Docker%20Compose-ready-2496ED?logo=docker&logoColor=white)](docker-compose.yml)

[نظرة عامة](#-نظرة-عامة) · [المزايا](#-ماذا-يفعل-النظام) · [البدء السريع](#-البدء-السريع) · [الوثائق](#-الوثائق) · [English](#autonomous-ai-empire)

</div>

---

## 🌍 نظرة عامة

**AUTONOMOUS AI EMPIRE** منصة مفتوحة المصدر تحوّل سيرفر Linux واحداً إلى منظومة أعمال رقمية تعمل من تلقاء نفسها:

- 🔎 **تبحث** عن فرص حقيقية على الإنترنت وتحفظ مصادر كل فرصة.
- 🧠 **تحلل وتختار** المشروع الأفضل بمعادلة تقييم موثقة، أو ترفضه مع سبب واضح.
- 🛠️ **تبني** منتجاً رقمياً حقيقياً داخل صندوق معزول وتختبره قبل النشر.
- 📣 **تسوّق وتبيع** عبر خطة حملة وصفحات متجر وبوابة عملاء.
- 💰 **تدير المال** بميزانية لكل مشروع، وسقف إنفاق، واحتياطي تشغيلي، وتوزيع أرباح بموافقتك.
- 📲 **ترسل التقارير** اليومية والأسبوعية والشهرية إلى Telegram، وتطلب موافقتك عند أي قرار مهم.

> هذا المستودع يحتوي **تنفيذاً كاملاً عاملاً**، وليس وثيقة تصميم. الخلفية تحتوي 50 اختباراً آلياً وواجهة Next.js تُبنى بنجاح.

### 🌐 اللغات

اللغة الرئيسية هي **الإنجليزية**. تدعم اللوحة والمتجر وبوابة العميل وبوت Telegram أيضاً: العربية (RTL)، الفرنسية، الألمانية، التركية، الصينية، الروسية، والإسبانية — **8 لغات كاملة** مع تبديل فوري من الواجهة ومن البوت عبر `/language <code>`. لإضافة لغة جديدة أضف ملفاً في `frontend/lib/locales/` وسجّله في `frontend/lib/i18n.js` وأضف كتالوجها في `backend/app/services/i18n.py`.

<img src="docs/screenshot-dashboard.png" alt="لوحة تحكم AUTONOMOUS AI EMPIRE" width="760">

<sub>لوحة التحكم: 10 وكلاء نشطون، سجل تدقيق سليم، وطلبات المالك في مكان واحد.</sub>

<img src="docs/screenshot-dashboard-ar.png" alt="لوحة التحكم بالعربية" width="760">

<sub>نفس اللوحة بالعربية (RTL) مع قائمة اختيار اللغة.</sub>

---

## ✨ ماذا يفعل النظام

- 🔁 يشغّل الحلقة الكاملة: **RESEARCH → ANALYZE → SELECT → BUILD → TEST → MARKET → SELL → MEASURE → IMPROVE**.
- 🧾 يجمع الفرص من نتائج بحث حقيقية ويحتفظ بمصادرها لكل فرصة.
- 📊 يقيّم الفرص بمعادلة موثقة ويبدأ مشروعاً أو يرفضه بسبب مكتوب.
- 🧪 يبني موقع منتج ثابتاً داخل بيئة معزولة، يجري اختباراً عليه، ثم يخدمه.
- 🗂️ يحفظ ميزانية وإيراد ومعايير إيقاف لكل مشروع (محفظة أعمال متعددة).
- 💵 يتتبع الإيراد، الرسوم، الاستردادات، تكاليف الذكاء الاصطناعي، البنية التحتية، الضرائب، وصافي الربح.
- 🛡️ يفرض حداً أدنى للاحتياطي وسقفاً تلقائياً للإنفاق؛ وما فوق السقف يحتاج موافقتك.
- 🔐 يسجل كل إجراء مهم في سلسلة تدقيق غير قابلة للتعديل بروابط SHA-256.
- 🙋 ينشئ طلب مالك منظماً عندما يلزم تدخل بشري (مفتاح بحث، حساب دفع، تحقق هوية).
- ⏯️ يستأنف المهمة المتوقفة تلقائياً بعد موافقتك على الطلب.
- 📨 يرسل تقارير يومية وأسبوعية وشهرية وتنبيهات حرجة إلى Telegram.
- 📈 يكتشف الأعطال المتكررة ويقترح تحسينات قابلة للقياس مع إمكانية التراجع.

---

## 🤖 الوكلاء العشرة

| الوكيل | المهمة الأساسية |
|---|---|
| 👔 **CEO** | الدورة اليومية، الأولويات، التفويض، التقارير |
| 🔍 **Market Research** | البحث في المصادر العامة وحفظ الأدلة |
| 🎯 **Business Strategy** | تقييم الفرص، الاختيار، إيقاف المشاريع الفاشلة |
| 💻 **Developer** | بناء واختبار مواقع المنتجات في صندوق معزول |
| 📦 **Product** | تحديد المنتج القابل للبيع وسعره |
| 📣 **Marketing** | خطة الحملة ومحتوى الإطلاق |
| 🤝 **Sales** | عروض الأسعار، الطلبات، المتابعة |
| 💬 **Customer Support** | الرد من المعرفة الموثقة والتصعيد عند الحاجة |
| 💰 **Finance** | الميزانية، التكاليف، التوزيع، الإقفال الشهري |
| 🛡️ **Risk & Compliance** | سلسلة التدقيق، الصلاحيات، ضوابط الإنفاق |

يتعاون الوكلاء عبر طابور مهام في قاعدة البيانات مع أولويات، إعادة محاولات، مفاتيح منع التكرار، قواطع كهربائية (Circuit Breakers)، وسجل رسائل داخلي.

---

## 🏗️ البنية

```text
backend/                     FastAPI, agents, services, tests
  app/agents/                10 agents, registry, base permissions
  app/services/              finance, research, AI providers, tasks, memory,
                             lifecycle, payments, acquisition, improvements,
                             sandbox, owner requests, orchestration
  app/api/                   owner API, customer portal, webhooks, dashboard
  app/bots/telegram_bot.py   long-polling bot
  app/worker.py              APScheduler loops (queue, notifications, daily/weekly/monthly)
  app/celery_app.py          optional Redis/Celery alternative
  tests/                     pytest suite (47 tests)
frontend/                    Next.js dashboard, storefront and customer portal
infra/                       Nginx, Prometheus, Grafana, backup script
docker-compose.yml           PostgreSQL, Redis, Qdrant, API, worker, Nginx, monitoring
docs/                        install, API keys, Telegram, payments, backup, architecture
```

**التقنيات:** Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL · Redis · Qdrant · LiteLLM · Next.js 14 · Docker Compose · Nginx (TLS) · Prometheus · Grafana · Telegram Bot API · Stripe / PayPal.

---

## 🚀 البدء السريع

الدليل الكامل: [docs/INSTALL.md](docs/INSTALL.md)

```bash
git clone https://github.com/hleliofficiel/EMPIRE.git empire && cd empire
cp backend/.env.example .env          # املأ القيم الحقيقية واحفظ الملف سرياً
mkdir -p infra/nginx/certs            # ضع fullchain.pem و privkey.pem هنا
docker compose up -d --build
docker compose logs -f api worker
```

ثم:

1. اضبط Telegram webhook (أو استخدم polling): [docs/TELEGRAM.md](docs/TELEGRAM.md)
2. أضف مفاتيح AI والبحث: [docs/API_KEYS.md](docs/API_KEYS.md)
3. أضف مزود دفع في وضع الاختبار: [docs/PAYMENTS.md](docs/PAYMENTS.md)
4. افتح اللوحة على `https://your-domain/` وسجّل الدخول بـ `OWNER_PASSWORD`
5. وافق على سياسة الأرباح وأول مشروع من Telegram أو اللوحة

### 💻 التشغيل المحلي والتطوير

```bash
# الخلفية والاختبارات
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/uvicorn app.main:app --reload --port 8000

# الواجهة
cd frontend
npm ci
API_URL=http://localhost:8000 npm run dev
```

مرجع API على `/api/docs`. فحوصات الصحة: `/healthz`، `/readyz`، `/metrics`.

---

## 💰 قواعد المال التي يفرضها الكود

1. لا يُحتسب إيراداً إلا الدفع المؤكَّد من مزود الدفع.
2. النقد لا يُعتبر محصلاً إلا بعد مطابقة كشف البنك.
3. يتوقف الإنفاق عند حد الاحتياطي الأدنى.
4. الإنفاق فوق `AUTO_SPEND_LIMIT_CENTS` يحتاج موافقتك.
5. لا يستطيع الوكلاء تغيير الاحتياطي، سقف الإنفاق، سياسة الأرباح، أو صلاحيات المالك.
6. تُقسَّم الأرباح حسب سياسة توافق عليها أنت؛ ويأخذ المالك باقي التقريب.
7. السحب طلب فقط — النظام لا يحوّل أموالاً إلى أي حساب.
8. سلسلة التدقيق تكشف أي تعديل على القيود السابقة.

---

## 🔒 الأمان باختصار

- تحكم عبر Telegram للمالك فقط، بتحقق من Telegram user id.
- API لوحة المالك برموز موقعة وتحديد لمعدل محاولات الدخول.
- العملاء يرون طلباتهم وفواتيرهم وتذاكرهم فقط.
- الكود المولَّد يعمل في مجلد منفصل بحدود CPU وذاكرة وحجم ملف وزمن، وبيئة منظفة، وبلا وكيل شبكة خارجي.
- جلب الصفحات يحجب العناوين الداخلية (SSRF) ويحترم `robots.txt`.
- الأسرار من متغيرات البيئة؛ وسجل التصفية يخفي القيم الشبيهة بالمفاتيح.

---

## 📚 الوثائق

- [التنصيب على VPS](docs/INSTALL.md)
- [مفاتيح API والأسرار](docs/API_KEYS.md)
- [إعداد بوت Telegram](docs/TELEGRAM.md)
- [المدفوعات والتسوية](docs/PAYMENTS.md)
- [النسخ الاحتياطي والاستعادة والترقية](docs/BACKUP.md)
- [البنية ونموذج البيانات](docs/ARCHITECTURE.md)
- [تغطية المراحل والاختبارات](docs/PHASES.md)

---

## ⚠️ حدود يجب أن تعرفها

- يحتاج النظام إلى مزود AI واحد على الأقل ومزود بحث واحد ليعمل بكامل طاقته. بدونهما ينشئ طلبات مالك ويبقى في انتظارك بدل اختلاق بيانات.
- Webhooks الدفع تُتحقق بسر توقيع Stripe. نقطة PayPal تقبل الأحداث فقط عند ضبط بيانات PayPal؛ فعّل التحقق من Webhooks في حساب PayPal.
- Qdrant جزء من الحزمة للبحث المتجهي، لكن الذاكرة في هذه النسخة تستخدم بحث PostgreSQL النصي. لا يوجد فهرس متجهات بعد.
- القرارات القانونية والضريبية والمحاسبية تبقى مسؤوليتك.

---

## 🏷️ الكلمات المفتاحية

`ai-agents` · `autonomous-agents` · `multi-agent-systems` · `agentic-ai` · `ai-automation` · `autonomous-business` · `llm` · `litellm` · `fastapi` · `nextjs` · `python` · `telegram-bot` · `docker` · `self-hosted` · `postgresql` · `qdrant` · `stripe` · `prometheus` · `grafana` · `open-source`

---

## License

Apache 2.0. See [LICENSE](LICENSE).

---

<div align="center">

## AUTONOMOUS AI EMPIRE

**An autonomous digital business organization that runs on your Linux VPS.**

Ten AI agents research markets, choose projects, build products, market, sell,
track money and report to you on Telegram. You remain the legal owner and keep
final control of money, accounts and security.

This repository contains a working implementation, not a design document.
The backend has 50 automated tests; run them with the command below.

**Languages:** English is the primary language. The dashboard, store, customer
portal and Telegram owner bot also speak Arabic (RTL), French, German, Turkish,
Chinese, Russian and Spanish — eight complete languages. Switch instantly from
the UI language menu or with `/language <code>` in Telegram. To add a language,
add `frontend/lib/locales/<code>.js`, register it in `frontend/lib/i18n.js`, and
add its catalog to `backend/app/services/i18n.py`.

<img src="docs/screenshot-dashboard.png" alt="AUTONOMOUS AI EMPIRE owner dashboard" width="760">

<sub>The owner dashboard: ten active agents, a healthy audit chain and owner requests in one place.</sub>

</div>

### What the system does

- Runs the loop **RESEARCH → ANALYZE → SELECT → BUILD → TEST → MARKET → SELL → MEASURE → IMPROVE**.
- Creates evidence-backed opportunities from real search results. Every opportunity keeps its sources.
- Scores opportunities with a documented formula and either starts a project or rejects it with a reason.
- Builds a real static product site inside a sandbox, runs a test against it, and serves the page.
- Keeps per-project budgets, revenue and stop criteria (multi-business portfolio).
- Tracks revenue, fees, refunds, AI costs, infrastructure, taxes and net profit.
- Enforces a reserve floor and an automatic spending limit. Money needs owner approval above the limit.
- Records every important action in an append-only audit chain with SHA-256 links.
- Raises a structured owner request when a human must act (search API, payment account, identity checks).
- Resumes the blocked task automatically after you approve the request.
- Sends daily, weekly and monthly reports plus critical alerts to Telegram.
- Detects repeated failures and proposes measurable improvements with rollback.

### Architecture

```text
backend/                     FastAPI, agents, services, tests
  app/agents/                10 agents, registry, base permissions
  app/services/              finance, research, AI providers, tasks, memory,
                             lifecycle, payments, acquisition, improvements,
                             sandbox, owner requests, orchestration
  app/api/                   owner API, customer portal, webhooks, dashboard
  app/bots/telegram_bot.py   long-polling bot
  app/worker.py              APScheduler loops (queue, notifications, daily/weekly/monthly)
  app/celery_app.py          optional Redis/Celery alternative
  tests/                     pytest suite (47 tests)
frontend/                    Next.js dashboard, storefront and customer portal
infra/                       Nginx, Prometheus, Grafana, backup script
docker-compose.yml           PostgreSQL, Redis, Qdrant, API, worker, Nginx, monitoring
```

#### Agents

| Agent | Main duty |
|---|---|
| CEO | Daily cycle, priorities, delegation, reports |
| Market Research | Search public sources, record evidence |
| Business Strategy | Score opportunities, choose, stop failing projects |
| Developer | Build and test product sites in a sandbox |
| Product | Define the sellable product and price |
| Marketing | Campaign plan and launch content |
| Sales | Quotes, orders, follow-up |
| Customer Support | Answer from verified knowledge, escalate |
| Finance | Budget, costs, allocation, monthly close |
| Risk & Compliance | Audit chain, permissions, spending controls |

Agents coordinate through a database task queue with priorities, retries,
deduplication keys, circuit breakers and an internal message log.

### Quick start on a VPS

Full steps: [docs/INSTALL.md](docs/INSTALL.md).

```bash
git clone https://github.com/hleliofficiel/EMPIRE.git empire && cd empire
cp backend/.env.example .env        # fill in real values, keep it private
mkdir -p infra/nginx/certs          # put fullchain.pem and privkey.pem here
docker compose up -d --build
docker compose logs -f api worker
```

Then:

1. Set the Telegram webhook (or use polling): [docs/TELEGRAM.md](docs/TELEGRAM.md).
2. Add AI and search API keys: [docs/API_KEYS.md](docs/API_KEYS.md).
3. Add a payment provider in test mode: [docs/PAYMENTS.md](docs/PAYMENTS.md).
4. Open the dashboard at `https://your-domain/` and sign in with `OWNER_PASSWORD`.
5. Approve the profit policy and the first project in Telegram or the dashboard.

### Local development

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm ci
API_URL=http://localhost:8000 npm run dev
```

The API reference is at `/api/docs`. Health checks: `/healthz`, `/readyz`, `/metrics`.

### Money rules the code enforces

1. Only provider-confirmed payments count as revenue.
2. Cash counts as settled only after your bank reconciliation.
3. Spending stops at the reserve floor.
4. Spending above `AUTO_SPEND_LIMIT_CENTS` needs owner approval.
5. Agents cannot change the reserve, the spend limit, the profit policy or owner privileges.
6. Profits are split by an owner-approved policy; the owner receives the rounding remainder.
7. Withdrawals are requests. The system never moves money to any account.
8. The audit chain detects any change to past entries.

### Security summary

- Owner-only Telegram control, checked by Telegram user id.
- Owner-only dashboard API with signed tokens and login rate limiting.
- Customers see only their own orders, invoices and tickets.
- Generated code runs in a separate directory with CPU, memory, file-size and
  time limits, a scrubbed environment and no outbound proxy.
- Page fetching blocks private addresses (SSRF) and respects `robots.txt`.
- Secrets come from environment variables; log scrubbing removes secret-like keys.

### Documentation

- [Install on a VPS](docs/INSTALL.md)
- [API keys and secrets](docs/API_KEYS.md)
- [Telegram bot setup](docs/TELEGRAM.md)
- [Payments and reconciliation](docs/PAYMENTS.md)
- [Backup, restore and upgrades](docs/BACKUP.md)
- [Architecture and data model](docs/ARCHITECTURE.md)
- [Phase coverage and tests](docs/PHASES.md)

### Limits you should know

- The system needs at least one AI provider and one search provider to operate fully.
  Without them it raises owner requests and stays idle instead of inventing data.
- Payment webhooks are verified with the Stripe signing secret. The PayPal endpoint
  accepts events only when PayPal credentials are configured; verify webhooks in
  your PayPal account settings.
- Qdrant is part of the stack for vector search, but memory in this version uses
  PostgreSQL text search. No vector index is built yet.
- Legal, tax and accounting decisions stay with you.

### License

Apache 2.0. See [LICENSE](LICENSE).
