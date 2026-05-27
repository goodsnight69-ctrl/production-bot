# Telegram Bot Commands

The bot is inline-keyboard first. Commands are only entry points into inline screens.

## User Commands

```text
/start
/start noir
/start sinwave
/start gareeb
/menu
/support
/tickets
/searchdemo <keyword>
```

## Inline Main Menu

```text
📂 Categories
💳 Pricing
👤 My Subscription
🔄 Renew
🎫 Support
❓ FAQ
```

Every major user screen includes:

```text
⬅ Back
🏠 Main Menu
```

## Admin Commands

Admin command access depends on RBAC permissions assigned in the dashboard.

```text
/admin
/pending
/approve <payment_id>
/reject <payment_id> <reason>
```

