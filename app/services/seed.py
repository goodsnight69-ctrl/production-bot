from sqlalchemy.ext.asyncio import AsyncSession

from app.services.categories import seed_categories_and_plans
from app.services.rbac import seed_rbac


async def seed_defaults(session: AsyncSession) -> None:
    await seed_categories_and_plans(session)
    await seed_rbac(session)


async def seed_plans(session: AsyncSession) -> None:
    await seed_categories_and_plans(session)

