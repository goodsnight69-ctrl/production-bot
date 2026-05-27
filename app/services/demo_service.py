from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AnalyticsEvent, Category, DemoCategory, Plan, PlanDemoLink, User
from app.utils.telegram import nav_row


SINWAVE_DEMO_TITLES = [
    "Neon Vault",
    "Afterdark Signals",
    "Pink Grid",
    "Cyber Lounge",
    "Midnight Clips",
    "Synth Archive",
    "Purple Room",
    "Locked Loops",
    "Night Pulse",
    "Glow Feed",
    "Private Frames",
    "Retro Stream",
    "Chrome Lane",
    "Laser Drop",
    "Dream Circuit",
    "Vapor Access",
    "Signal Plus",
    "Shadow Preview",
    "Holo Trail",
    "Grid Premium",
    "Pulse Room",
    "Arcade Lock",
    "Neon Lite",
    "Afterglow",
    "Vault Zero",
    "Prism Path",
    "Wave Plus",
    "Pink Noise",
    "Night Grid",
    "Final Gate",
    "Mirror Room",
    "Private Relay",
    "Cyber Stack",
    "Ultra Teaser",
    "Late Signal",
    "Full Spectrum",
]


async def seed_demo_categories(session: AsyncSession) -> None:
    existing = await session.scalar(select(DemoCategory.id).limit(1))
    if existing:
        return
    sinwave = await session.scalar(select(Category).where(Category.slug == "sinwave"))
    if sinwave:
        for index, title in enumerate(SINWAVE_DEMO_TITLES, start=1):
            session.add(
                DemoCategory(
                    category_id=sinwave.id,
                    category_slug=sinwave.slug,
                    title=title,
                    description=f"{title} preview corridor with watermarked samples and locked premium teasers.",
                    preview_url=f"{sinwave.demo_bot_url or 'https://t.me/SinWaveDemoBot'}?start=cat{index}",
                    demo_bot_url=sinwave.demo_bot_url or "https://t.me/SinWaveDemoBot",
                    locked_teaser="Premium posts unlock after verified subscription access.",
                )
            )
    for slug, title, bot in [
        ("noir", "Black Gold Preview", "https://t.me/NoirPreviewBot"),
        ("gareeb", "Budget Premium Trial", "https://t.me/GareebTrialBot"),
    ]:
        category = await session.scalar(select(Category).where(Category.slug == slug))
        if category:
            session.add(
                DemoCategory(
                    category_id=category.id,
                    category_slug=category.slug,
                    title=title,
                    description=f"{title} demo with protected previews, locked posts, and unlock CTA.",
                    preview_url=category.demo_bot_url or bot,
                    demo_bot_url=category.demo_bot_url or bot,
                    locked_teaser="Unlock full access after payment verification.",
                )
            )
    await session.commit()


async def demo_page(session: AsyncSession, category_slug: str, page: int = 1, query: str | None = None, per_page: int = 6) -> tuple[str, InlineKeyboardMarkup]:
    stmt = (
        select(DemoCategory)
        .where(DemoCategory.category_slug == category_slug, DemoCategory.is_active.is_(True), DemoCategory.deleted_at.is_(None))
        .order_by(DemoCategory.title)
    )
    if query:
        stmt = stmt.where(DemoCategory.title.ilike(f"%{query}%"))
    rows = (await session.scalars(stmt)).all()
    total_pages = max(1, (len(rows) + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    selected = rows[(page - 1) * per_page : page * per_page]

    lines = [f"<b>{category_slug.title()} demo categories</b>", f"Page {page}/{total_pages}"]
    keyboard_rows = []
    for demo in selected:
        lines.append(f"\n<b>{demo.title}</b>\n{demo.description}\n<i>{demo.locked_teaser}</i>")
        keyboard_rows.append([InlineKeyboardButton(text=f"Open {demo.title}", url=demo.preview_url)])
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"demos:{category_slug}:{page - 1}"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"demos:{category_slug}:{page + 1}"))
    if nav:
        keyboard_rows.append(nav)
    keyboard_rows.append([InlineKeyboardButton(text="💰 Unlock Full Access", callback_data=f"plans:{category_slug}")])
    keyboard_rows.append(nav_row(f"cat:{category_slug}"))
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=keyboard_rows)


async def plan_demo_page(session: AsyncSession, category_slug: str, plan_code: str, page: int = 1, per_page: int = 5) -> tuple[str, InlineKeyboardMarkup]:
    plan = await session.scalar(
        select(Plan).where(
            Plan.category_slug == category_slug,
            Plan.code == plan_code,
            Plan.is_active.is_(True),
            Plan.deleted_at.is_(None),
        )
    )
    if not plan:
        return "Plan unavailable.", InlineKeyboardMarkup(inline_keyboard=[nav_row(f"plans:{category_slug}")])

    rows = (
        await session.scalars(
            select(PlanDemoLink)
            .where(PlanDemoLink.plan_id == plan.id, PlanDemoLink.is_active.is_(True), PlanDemoLink.deleted_at.is_(None))
            .order_by(PlanDemoLink.sort_order, PlanDemoLink.title)
        )
    ).all()
    if not rows:
        return (
            f"<b>{plan.name} demos</b>\n\nNo plan-specific demos are configured yet. Use the category demo preview for now.",
            InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎬 Category Demos", callback_data=f"demos:{category_slug}:1")], nav_row(f"plan:{category_slug}:{plan_code}")]),
        )

    total_pages = max(1, (len(rows) + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    selected = rows[(page - 1) * per_page : page * per_page]
    lines = [f"<b>{plan.name} demos</b>", f"Page {page}/{total_pages}"]
    keyboard_rows = []
    for demo in selected:
        lines.append(f"\n<b>{demo.title}</b>\n{demo.instructions or 'Preview this plan before purchase.'}")
        keyboard_rows.append([InlineKeyboardButton(text=f"Open {demo.title}", url=demo.url)])
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"plan_demos:{category_slug}:{plan_code}:{page - 1}"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"plan_demos:{category_slug}:{plan_code}:{page + 1}"))
    if nav:
        keyboard_rows.append(nav)
    keyboard_rows.append([InlineKeyboardButton(text="💰 Buy Plan", callback_data=f"buy:{category_slug}:{plan_code}")])
    keyboard_rows.append(nav_row(f"plan:{category_slug}:{plan_code}"))
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=keyboard_rows)


async def track_demo_click(session: AsyncSession, user: User | None, category_slug: str, payload: dict | None = None) -> None:
    session.add(
        AnalyticsEvent(
            event_name="demo_click",
            category_slug=category_slug,
            user_id=user.id if user else None,
            payload=payload or {},
        )
    )
    await session.commit()
