# Messora Production Deployment Checklist

## 1. Database (Neon Launch or India VPS PostgreSQL 17)
- [ ] Provision PostgreSQL in **Mumbai / Singapore** region for low Shirpur latency.
- [ ] Configure `DATABASE_URL` with `?ssl=require` and pool settings (`DB_POOL_SIZE=15`, `DB_STATEMENT_TIMEOUT_MS=5000`).
- [ ] Set `ENABLE_DB_RLS=true` to enforce PostgreSQL Row-Level Security policies alongside FastAPI tenant scoping.
- [ ] Run `alembic upgrade head` (and optionally seed initial Super Admin).

## 2. Cloudflare R2 Object Storage
- [ ] Create `messora-public` bucket (connected to custom domain e.g. `https://media.messora.in` with public read).
- [ ] Create `messora-private` bucket (strictly private; served only via 90-second presigned URLs).
- [ ] Create `messora-backups` bucket for encrypted daily `pg_dump` artifacts.
- [ ] Configure R2 CORS policy allowing `PUT` from `https://messora.in` / `https://messora.pages.dev`.

## 3. Backend API (VPS Docker Compose or Render Starter)
- [ ] Copy `backend/.env.production.example` to `.env.production` and fill all secrets.
- [ ] Generate VAPID keys via `python backend/scripts/generate_vapid_keys.py`.
- [ ] Set `ALLOWED_ORIGINS` strictly to your production frontend origin(s) — never `*`.
- [ ] Start Redis + Gunicorn/Uvicorn (`docker compose -f docker-compose.prod.yml up -d`).
- [ ] Verify `GET https://api.messora.in/api/v1/health` returns `{"status":"ok","database":"ok"}` and `/docs` is disabled (`404`) in `production`.

## 4. Frontend PWA (Cloudflare Pages)
- [ ] Set `VITE_API_BASE_URL=https://api.messora.in/api/v1` and `VITE_VAPID_PUBLIC_KEY=...`.
- [ ] Build command: `npm ci && npm run build` | Output directory: `dist`.
- [ ] Confirm `_redirects` and `_headers` are present in `dist/` (especially `no-cache, no-store` on `/sw.js` and `/manifest.webmanifest`).

## 5. Razorpay Live & Automated Cron Jobs
- [ ] Set Razorpay live keys (`RAZORPAY_MODE=live`) and configure Webhook URL `https://api.messora.in/api/v1/payments/webhooks/razorpay` subscribing to `payment.captured`.
- [ ] Schedule **Hourly** `POST /api/v1/internal/run-expiry-check` with header `X-Cron-Secret: $INTERNAL_CRON_SECRET`.
- [ ] Schedule **Every 15 Minutes** `POST /api/v1/internal/reconcile-payments` with header `X-Cron-Secret: $INTERNAL_CRON_SECRET`.
- [ ] Configure GitHub Secrets (`PROD_DATABASE_URL`, `BACKUP_AGE_PUBLIC_KEY`, `R2_BACKUP_*`) and run `.github/workflows/db-backup.yml` manually once to verify backup + restore.
