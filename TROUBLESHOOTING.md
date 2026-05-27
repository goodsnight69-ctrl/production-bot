# Troubleshooting

## Dashboard login fails

- Create the first admin with `operations-manager` role.
- Confirm `JWT_SECRET` is set and at least 32 characters.
- Check dashboard logs:

```bash
docker compose logs -f dashboard
```

## Bot does not respond

- Confirm `BOT_TOKEN` is correct.
- Confirm the bot service is running:

```bash
docker compose logs -f bot
```

- Confirm migrations ran:

```bash
docker compose run --rm dashboard alembic upgrade head
```

## Invite links fail

- Add the bot as admin in each paid channel/group.
- Set channel IDs in `.env` or dashboard category settings.

## OCR fails

- Docker installs Tesseract automatically.
- For local non-Docker runs, install Tesseract first.

## Tests do not run locally

Install dependencies first:

```bash
pip install -r requirements.txt
python -m pytest tests
```

