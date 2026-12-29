# Messora Disaster Recovery Runbook

## 1. Backup Architecture
- **Schedule:** Daily automated `pg_dump` (`--format=custom --compress=9 --no-owner --no-acl`) at `02:30 IST` (`21:00 UTC`) via `.github/workflows/db-backup.yml`.
- **Encryption:** Asymmetric `age` encryption (`BACKUP_AGE_PUBLIC_KEY`). Private `age` key MUST be stored offline in a hardware-backed password manager — never in GitHub Secrets or server `.env`.
- **Storage & Retention:** Cloudflare R2 private bucket (`R2_BACKUP_BUCKET`) with **7 daily**, **4 weekly**, and **6 monthly** backups + SHA-256 checksums.

## 2. Step-by-Step Database Restore
1. Download the encrypted dump and checksum from R2:
   ```bash
   aws s3 cp "s3://$R2_BACKUP_BUCKET/daily/messora-YYYYMMDD-HHMMSS.dump.age" . --endpoint-url "$R2_ENDPOINT_URL"
   aws s3 cp "s3://$R2_BACKUP_BUCKET/daily/messora-YYYYMMDD-HHMMSS.dump.age.sha256" . --endpoint-url "$R2_ENDPOINT_URL"
   sha256sum -c messora-YYYYMMDD-HHMMSS.dump.age.sha256
   ```
2. Decrypt with your offline `age` identity key:
   ```bash
   age --decrypt -i ~/.config/age/messora-restore.key -o messora.dump messora-YYYYMMDD-HHMMSS.dump.age
   ```
3. Restore into a clean target PostgreSQL database:
   ```bash
   pg_restore --clean --if-exists --no-owner --no-acl -d "$TARGET_DATABASE_URL" messora.dump
   ```
4. Run migrations to verify schema head:
   ```bash
   cd backend && alembic upgrade head
   ```
5. Securely delete temporary decrypted files (`shred -u messora.dump` / `rm -f messora.dump`).

## 3. Neon ↔ India VPS Migration Checklist
1. Put API into maintenance mode or scale workers to 0 briefly to prevent split writes.
2. Take fresh `pg_dump --format=custom` from source DB.
3. Restore into target Neon Launch / Mumbai VPS PostgreSQL instance.
4. Verify row counts on `users`, `messes`, `subscriptions`, `payments`, `meal_passes`, `reviews`.
5. Update `DATABASE_URL` in production secrets, restart API, verify `/api/v1/health`.

## 4. Secret Rotation Checklist
- **JWT_SECRET_KEY:** Rotating invalidates all active 15-minute access tokens gracefully.
- **RAZORPAY_KEY_SECRET / RAZORPAY_WEBHOOK_SECRET:** Update in Razorpay Dashboard and API `.env` together.
- **INTERNAL_CRON_SECRET:** Update in scheduler/cron runner and API `.env` together.
- **VAPID Keys:** Generating new keys (`python backend/scripts/generate_vapid_keys.py`) requires users to re-opt into browser push.

## 5. Quarterly Restore Drill Schedule
- On the 1st Sunday of each quarter, restore the latest `weekly/` `.dump.age` into an isolated staging DB, verify `alembic current`, run `pytest`, and log RTO/RPO timings.
