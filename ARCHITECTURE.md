# Architecture

```mermaid
flowchart LR
  U["Telegram users"] --> B["aiogram bot"]
  B --> P["Payment service"]
  P --> O["OCR extractor"]
  P --> F["Fraud analyzer"]
  F --> DB[(PostgreSQL)]
  P --> A["Access service"]
  A --> TG["Private Telegram channels"]
  P --> I["Invoice generator"]
  P --> L["Topic logger"]
  L --> SG["Admin topic supergroup"]
  Admin["Admins"] --> D["FastAPI dashboard"]
  Admin --> AB["Admin bot commands"]
  D --> DB
  W["APScheduler worker"] --> DB
  W --> TG
  R[(Redis)] --> B
```

## Boundaries

- Users: Telegram bot only.
- Admins: Telegram admin commands plus secure dashboard.
- Demo content: separate demo bots/channels, not the main bot.
- Payments: single QR/UPI surface with AI verification and manual fallback.
- Invoices: local PDF storage plus database records.

## Main packages

- `app/handlers`: Telegram bot flows.
- `app/services`: payment, access, invoice, analytics, topics, demos.
- `app/ocr`: OCR preprocessing and parsing.
- `app/fraud_detection`: screenshot risk scoring.
- `app/dashboard`: FastAPI admin dashboard and templates.
- `app/database`: SQLAlchemy models and sessions.
- `app/tasks`: expiry cleanup, renewal reminders, reports, backups.

