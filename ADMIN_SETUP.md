# Admin Setup Guide

## Create owner admin

```bash
docker compose run --rm dashboard python scripts/create_admin.py
```

The script assigns the admin to a dashboard role. The dashboard uses email, password, JWT session cookies, CSRF protection, brute-force lockout, and dynamic RBAC permissions.

## Add Telegram admin commands

When creating the admin, provide the admin's Telegram ID. That account can use:

```text
/admin
/pending
/approve <payment_id>
/reject <payment_id> <reason>
```

## Dashboard access policy

The dashboard is strictly admin-only.

- Never send dashboard URLs to users.
- Keep it behind HTTPS.
- Use `ADMIN_IP_WHITELIST` for office/VPN IPs.
- Rotate admin passwords and remove inactive admins.
- Review `logs` and `device_fingerprints` tables for suspicious admin sessions.

## Payment review workflow

1. AI verifier marks payments as verified, flagged, or rejected.
2. Verified payments receive access and invoice automatically.
3. Flagged payments appear in dashboard and `/pending`.
4. Admin approves or rejects.
5. Approval grants invite link, creates access code, and generates invoice.

## Topic logging

Create a Telegram supergroup with topics enabled. Add the bot as admin. Copy each topic ID into `.env`.

Recommended topics:

- Noir Logs
- Sin Wave Logs
- Gareeb Logs
- Flagged Payments
- System Logs
- Fraud Alerts
