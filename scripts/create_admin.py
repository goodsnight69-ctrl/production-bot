import asyncio
import getpass

from sqlalchemy import select

from app.database.models import Admin, AdminRoleAssignment, Role
from app.database.session import async_session_factory
from app.services.seed import seed_defaults
from app.utils.security import hash_password


async def main() -> None:
    email = input("Admin email: ").strip().lower()
    telegram_raw = input("Telegram ID (optional): ").strip()
    role_slug = input("Role slug [operations-manager]: ").strip() or "operations-manager"
    password = getpass.getpass("Password: ")
    async with async_session_factory() as session:
        await seed_defaults(session)
        existing = await session.scalar(select(Admin).where(Admin.email == email))
        if existing:
            raise SystemExit("Admin already exists")
        role = await session.scalar(select(Role).where(Role.slug == role_slug))
        if role is None:
            raise SystemExit(f"Role not found: {role_slug}")
        admin = Admin(
            email=email,
            telegram_id=int(telegram_raw) if telegram_raw else None,
            password_hash=hash_password(password),
        )
        session.add(admin)
        await session.flush()
        session.add(AdminRoleAssignment(admin_id=admin.id, role_id=role.id))
        await session.commit()
    print(f"Admin created with role: {role_slug}")


if __name__ == "__main__":
    asyncio.run(main())

