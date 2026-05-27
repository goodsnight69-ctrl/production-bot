# Deployment Guide

## Ubuntu VPS

1. Install Docker and Docker Compose.
2. Clone/copy this project to the server.
3. Create `.env` from `.env.example`.
4. Put the universal QR image at `storage/universal_qr.png`.
5. Start services:

```bash
docker compose up -d --build
```

6. Create the first admin:

```bash
docker compose run --rm dashboard python scripts/create_admin.py
```

7. Put Nginx/Caddy in front of the dashboard with HTTPS.
8. Restrict dashboard access using `ADMIN_IP_WHITELIST` and firewall rules.

## Railway

- Use PostgreSQL and Redis plugins.
- Set all environment variables from `.env.example`.
- Deploy three processes:
  - Dashboard: `uvicorn app.main_dashboard:app --host 0.0.0.0 --port $PORT`
  - Bot: `python -m app.main_bot`
  - Worker: `python -m app.worker`
- Run `alembic upgrade head` as a one-off migration command.

## Render

- Create PostgreSQL and Redis services.
- Create a web service for dashboard.
- Create background workers for bot and worker.
- Add a pre-deploy command: `alembic upgrade head`.

## DigitalOcean

- Either use App Platform with managed PostgreSQL/Redis, or use a Docker droplet.
- For droplets, follow the Ubuntu VPS steps.
- Enable backups on managed databases.

## Production hardening checklist

- HTTPS only.
- Strong `JWT_SECRET`.
- Admin IP whitelist enabled.
- Dynamic RBAC role assigned for every admin.
- Bot admin permissions limited to required channels/groups.
- Database backups tested with `scripts/restore_postgres.sh`.
- Sentry or another error monitor configured.
- Dashboard not linked from the bot or public pages.
