from datetime import datetime
from pathlib import Path

from app.configs.settings import get_settings
from app.services.topic_logger import log_system


async def create_backup_marker(bot=None) -> Path:
    settings = get_settings()
    backup_dir = Path(settings.backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    marker = backup_dir / f"backup-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}.txt"
    marker.write_text(
        "Run scripts/backup_postgres.sh with production credentials or configure managed database snapshots.\n",
        encoding="utf-8",
    )
    if bot:
        await log_system(bot, f"Backup marker created: {marker}")
    return marker
