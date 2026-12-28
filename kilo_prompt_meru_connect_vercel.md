# Task: build MERU Connect, a community management system

Act as a senior Python engineer. Build a web app for a community programme in Taman Meru Indah and Meru, Klang (plan period 2027–2029). UI language: Bahasa Melayu. Code and comments: English. Mobile-first.

Work in phases. Before writing code, show me the database schema, folder structure and plan, then wait for approval. After each phase, run the tests, show the results, commit, and stop for review.

## Stack
- Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic
- Jinja2 + HTMX + Tailwind, Chart.js for dashboards
- Hosting: Vercel; file storage: Vercel Blob
- PostgreSQL on Neon with psycopg 3
- pytest, ruff, GitHub Actions

## Neon database
- Read DATABASE_URL (pooled, for the app) and DATABASE_URL_DIRECT (for Alembic) from environment variables. Require SSL.
- With the pooled connection, disable server-side prepared statements (prepare_threshold=None) and enable pool_pre_ping.
- Use a separate Neon branch for development and testing. Never run tests against production.
- All schema changes go through Alembic migrations.

## GitHub
- Private repository with .gitignore, .env.example and README (setup steps in Bahasa Melayu).
- Never commit credentials or real resident data. Use fake seed data.
- Feature branches and pull requests. CI runs ruff, pytest and a migration check on every pull request.

## Public complaint form (no login)
- Anyone can submit a complaint without an account or login. This is the home page's main button.
- Fields: category, location, description, name, phone, consent checkbox, optional photo. Allow the photo to be skipped with no penalty.
- After submission, show a reference number. The public can check status with reference number plus phone number, and sees only status and public updates, never internal notes or other people's data.
- Stop spam without accounts: Cloudflare Turnstile verified on the server, a honeypot field, and rate limiting stored in Postgres or an external store (not in memory, because serverless instances do not share it).
- Login is required only for admin, treasurer, unit head and volunteer pages.

## Deployment on Vercel
- Run FastAPI on Vercel's Python runtime (Python 3.12). Connect the GitHub repository so pull requests get preview deployments and main deploys to production.
- Preview deployments use the Neon development branch. Only production uses the production database.
- The function filesystem is not permanent. Store photos and receipts in Vercel Blob with private access, never on local disk or as database blobs.
- Request and response bodies are limited to 4.5 MB. Resize images in the browser and upload large files directly to Blob.
- Run Alembic migrations as a separate, manually approved GitHub Actions step, not at app startup.
- Keep secrets in Vercel environment variables. Build Tailwind CSS before deployment, and choose a PDF library that works on Vercel without system packages.
- Check current Vercel documentation for configuration instead of relying on memory.

## Roles
admin, treasurer, unit head, volunteer, public. Check permissions on the server for every request.

## Modules, by phase
1. Login, roles, audit log, complaints (Meru Fix): public submission form, categories (drainage, streetlight, pothole, flood, other), photo optional, reference number, status flow (new, assigned, in progress, closed), due date, public status check by reference number plus phone.
2. Volunteers and programmes: registration, 8 strategic areas, event calendar, attendance.
3. Welfare and finance: aid applications with eligibility notes, equipment loans, income and expenses, budget per area (2027 total RM36,000), receipt upload, two-person approval for payments.
4. CSR and analytics: sponsors, KPI dashboard (target against actual), monthly and 100-day reports exported to PDF, public page with totals only.

## 2027 KPI targets (editable in the admin screen)
48 programmes, 50 active volunteers, 200 complaints assisted, 60% complaint resolution, 75% satisfaction, 10 partner organisations, 30 businesses in directory, RM15,000 CSR, 12 financial reports.

## Privacy and security
- Follow Malaysia's Personal Data Protection Act 2010 and its amendments: consent notice, collect the minimum, retention period, delete or correct on request.
- Do not collect IC numbers unless I approve. Do not collect political affiliation or voting preference. Services are open to everyone.
- Restrict welfare records to authorised roles. Hash passwords with argon2, add CSRF protection, rate-limit public forms and validate uploads.

## Done means
- Fresh clone runs with the README steps.
- Tests cover permissions, complaint status changes and finance totals.
- Dashboards show real database values, never hard-coded numbers.
- If something is unclear, ask me. Do not invent requirements.
