# Premium Telegram Subscription OS

Production-oriented Telegram subscription management ecosystem built with Python 3.12, aiogram 3, FastAPI, PostgreSQL, Redis, OpenCV/OCR, JWT auth, APScheduler, Docker, and Tailwind templates.

Users interact only through Telegram. The web dashboard is admin-only and should be deployed behind HTTPS, JWT/session auth, RBAC permissions, optional IP allowlisting, and CSRF protection.

## What is included

- Category deep links: `?start=noir`, `?start=sinwave`, `?start=gareeb`
- Separate brand experiences for Noir Society, Sin Wave, and Bhabhi Culture
- Sin Wave paginated/searchable demo category browser
- Universal QR/UPI payment flow
- AI-assisted screenshot verification with OCR, image hashing, metadata checks, duplicate detection, and risk scoring
- Flagged payment review through admin bot commands and admin dashboard
- Telegram topic/corridor logging for category logs, flagged payments, fraud alerts, and system logs
- Automatic private invite links, access codes, subscription expiry, and reminders
- PDF invoice generation with category-specific themes
- Admin-only FastAPI dashboard with analytics, payments, users, plans, categories, roles, permissions, subscriptions, invoices, CSV export, JWT cookies, audit logs, and IP whitelist option
- Analytics events for starts, demo clicks, payments, reminders, conversions, and fraud
- Referrals, coupons, wallet ledger, device fingerprint records, and backup scripts

## Quick start

```bash
cp .env.example .env
# edit .env with bot token, UPI ID, JWT secret, channel IDs, topic IDs
docker compose up --build
```

For upgrades, run migrations explicitly:

```bash
docker compose run --rm dashboard alembic upgrade head
```

Create the first admin:

```bash
docker compose run --rm dashboard python scripts/create_admin.py
```

Open the admin dashboard at `http://localhost:8000`. Do not share this URL with users.

## Telegram setup

1. Create the main sales bot with BotFather and set `BOT_TOKEN`.
2. Create or configure separate demo bots/channels:
   - `NoirPreviewBot`
   - `SinWaveDemoBot`
   - `GareebTrialBot`
3. Create private paid channels/groups for each category and set:
   - `NOIR_CHANNEL_ID`
   - `SINWAVE_CHANNEL_ID`
   - `GAREEB_CHANNEL_ID`
4. Create a Telegram supergroup with topics enabled and set:
   - `TOPIC_GROUP_ID`
   - `TOPIC_NOIR_LOGS`
   - `TOPIC_SINWAVE_LOGS`
   - `TOPIC_GAREEB_LOGS`
   - `TOPIC_FLAGGED_PAYMENTS`
   - `TOPIC_SYSTEM_LOGS`
   - `TOPIC_FRAUD_ALERTS`

The bot account must be admin in paid channels and the logging supergroup.

## Admin bot commands

- `/admin`
- `/pending`
- `/approve <payment_id>`
- `/reject <payment_id> <reason>`

See [BOT_COMMANDS.md](BOT_COMMANDS.md) for the full inline bot command map.

## Tests

```bash
docker compose run --rm dashboard python -m pytest tests
```

## Dashboard security

- Users must never be sent dashboard links.
- Use `ADMIN_IP_WHITELIST` in production.
- Use HTTPS at the reverse proxy.
- Create admins with `scripts/create_admin.py` and assign dashboard roles.
- Keep `JWT_SECRET` long and private.
- Treat exported CSVs and invoices as sensitive financial records.

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python -m app.main_bot
uvicorn app.main_dashboard:app --reload
python -m app.worker
```

Tesseract must be installed locally for OCR:

```bash
brew install tesseract
```

## Notes on device fingerprinting

Users do not access the dashboard, so browser/IP fingerprints are only available for admins and any future owned web/API surfaces. User risk scoring is based on Telegram behavior, payment screenshot signals, duplicate hashes, referrals, and subscription activity.
