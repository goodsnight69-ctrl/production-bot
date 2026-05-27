from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import Category, Plan


@dataclass(frozen=True)
class DefaultPlan:
    code: str
    name: str
    label: str
    amount_paise: int
    duration_days: int | None
    features: tuple[str, ...]
    most_popular: bool = False
    discount_percent: int = 0


@dataclass(frozen=True)
class DefaultCategory:
    slug: str
    name: str
    aliases: tuple[str, ...]
    theme: str
    theme_color: str
    welcome_message: str
    animation_text: str
    demo_bot_url: str
    channel_env_name: str
    plans: tuple[DefaultPlan, ...]


DEFAULT_CATEGORIES: tuple[DefaultCategory, ...] = (
    DefaultCategory(
        slug="noir",
        name="Noir Society",
        aliases=("noir", "noirsociety"),
        theme="luxury",
        theme_color="#d4af37",
        welcome_message="╔═━────── ◇ ──────━═╗\n      𝑵𝑶𝑰𝑹 𝑺𝑶𝑪𝑰𝑬𝑻𝒀\n╚═━────── ◇ ──────━═╝\n\n🎬 Ads dekh dekh ke bore ho gaye?\n🔥 Ab time hai premium experience ka.\n💎 Private access. Zero bakchodi. Pure premium vibes.",
       animation_text="Ads dekh dekh ke bore ho gaye?\nOpening the black-gold premium corridor...",
        demo_bot_url="https://t.me/NoirPreviewBot",
        channel_env_name="noir_channel_id",
        plans=(
            DefaultPlan("noir_1m", "1 Month", "1 Month - ₹999", 99900, 30, ("Private drops", "Priority renewals"), True),
            DefaultPlan("noir_3m", "3 Months", "3 Months - ₹2,499", 249900, 90, ("Best value", "Elite support")),
            DefaultPlan("noir_lifetime", "Lifetime", "Lifetime - ₹9,999", 999900, None, ("Permanent access", "Founder badge")),
            DefaultPlan("noir_custom", "Custom Days", "Custom Days", 0, None, ("Choose exact access days",)),
        ),
    ),
    DefaultCategory(
        slug="sinwave",
        name="Sin Wave",
        aliases=("sinwave", "sin", "wave"),
        theme="cyberpunk",
        theme_color="#ff3bd4",
        welcome_message="╭━━━〔 ⚡ 𝑺𝑰𝑵 𝑾𝑨𝑽𝑬 ⚡ 〕━━━╮\n\n📦 Multiple premium channels\n🔥 Daily fresh content drops\n🚀 Premium upgrades with unlimited fun\n🎭 Explore every category in one place\n\n╰━━━〔 UNLOCK THE WAVE 〕━━━╯",
        animation_text="⏳ Connecting premium channels...\nLoading Sin Wave access...",
        demo_bot_url="https://t.me/SinWaveDemoBot",
        channel_env_name="sinwave_channel_id",
        plans=(
            DefaultPlan("sinwave_1m", "Wave Pass", "Wave Pass - ₹799", 79900, 30, ("30+ categories", "Daily updates")),
            DefaultPlan("sinwave_3m", "Neon Stack", "Neon Stack - ₹1,999", 199900, 90, ("Most popular", "Priority category requests"), True),
            DefaultPlan("sinwave_lifetime", "Full Grid", "Full Grid - ₹7,999", 799900, None, ("Lifetime grid access", "Private drops")),
        ),
    ),
    DefaultCategory(
        slug="gareeb",
        name="Bhabhi Culture",
        aliases=("gareeb", "gupm", "ultrapro"),
        theme="meme_premium",
        theme_color="#22c55e",
        welcome_message="╭────༺♡༻────╮\n  𝐁𝐇𝐀𝐁𝐇𝐈 𝐂𝐔𝐋𝐓𝐔𝐑𝐄\n╰────༺♡༻────╯\n\n🔥 Desi vibes only\n💃 Premium entertainment\n📦 Daily fresh content drops\n\nKam paiso mai premium maze.\nPick a pack and unlock the private channel.",
        animation_text="Loading value-for-money premium mode...",
        demo_bot_url="https://t.me/GareebTrialBot",
        channel_env_name="gareeb_channel_id",
        plans=(
            DefaultPlan("gareeb_99", "Starter", "₹99 Starter", 9900, 7, ("Trial access", "Demo previews")),
            DefaultPlan("gareeb_199", "Plus", "₹199 Plus", 19900, 15, ("More access", "Faster unlocks"), True),
            DefaultPlan("gareeb_499", "Max", "₹499 Max", 49900, 45, ("Extended access", "Bonus drops")),
            DefaultPlan("gareeb_999", "Ultra Pro Max", "₹999 Ultra Pro Max", 99900, 120, ("Best duration", "Priority support")),
        ),
    ),
)


def amount_to_rupees(amount_paise: int) -> str:
    return f"₹{amount_paise / 100:,.0f}"


async def seed_categories_and_plans(session: AsyncSession) -> None:
    for index, default in enumerate(DEFAULT_CATEGORIES):
        category = await session.scalar(select(Category).where(Category.slug == default.slug))
        if category is None:
            category = Category(
                slug=default.slug,
                category_slug=default.slug,
                name=default.name,
                landing_title=default.name,
                landing_description=default.welcome_message,
                onboarding_message=default.welcome_message,
                theme=default.theme,
                theme_color=default.theme_color,
                welcome_message=default.welcome_message,
                animation_text=default.animation_text,
                custom_button_text="View Plans",
                demo_bot_url=default.demo_bot_url,
                demo_bot_link=default.demo_bot_url,
                special_start_param=default.slug,
                sort_order=index,
                settings_json={"aliases": list(default.aliases), "channel_env_name": default.channel_env_name},
            )
            session.add(category)
            await session.flush()
        else:
            category.category_slug = category.category_slug or category.slug
            category.landing_title = category.landing_title or category.name
            category.landing_description = category.landing_description or category.welcome_message
            category.onboarding_message = category.onboarding_message or category.welcome_message
            category.custom_button_text = category.custom_button_text or "View Plans"
            category.demo_bot_link = category.demo_bot_link or category.demo_bot_url
            category.special_start_param = category.special_start_param or category.slug
        for plan_index, default_plan in enumerate(default.plans):
            plan = await session.scalar(select(Plan).where(Plan.category_id == category.id, Plan.code == default_plan.code))
            if plan is None:
                session.add(
                    Plan(
                        category_id=category.id,
                        category_slug=category.slug,
                        code=default_plan.code,
                        name=default_plan.name,
                        label=default_plan.label,
                        amount_paise=default_plan.amount_paise,
                        duration_days=default_plan.duration_days,
                        discount_percent=default_plan.discount_percent,
                        features={"items": list(default_plan.features)},
                        metadata_json={},
                        is_most_popular=default_plan.most_popular,
                        sort_order=plan_index,
                    )
                )
    await session.commit()


async def active_categories(session: AsyncSession) -> list[Category]:
    return (
        await session.scalars(
            select(Category)
            .where(Category.is_active.is_(True), Category.is_visible.is_(True), Category.deleted_at.is_(None))
            .order_by(Category.sort_order, Category.name)
        )
    ).all()


async def get_category(session: AsyncSession, slug: str) -> Category:
    category = await session.scalar(
        select(Category)
        .options(selectinload(Category.plans))
        .where(Category.slug == slug, Category.is_active.is_(True), Category.deleted_at.is_(None))
    )
    if category:
        return category
    fallback = await session.scalar(
        select(Category)
        .options(selectinload(Category.plans))
        .where(Category.is_active.is_(True), Category.deleted_at.is_(None))
        .order_by(Category.sort_order)
        .limit(1)
    )
    if fallback is None:
        raise LookupError("No active categories configured")
    return fallback


async def get_category_from_start_arg(session: AsyncSession, raw_arg: str | None) -> Category:
    value = (raw_arg or "").strip().lower()
    if "_ref_" in value:
        value = value.split("_ref_", 1)[0]
    categories = await active_categories(session)
    for category in categories:
        aliases = set(category.settings_json.get("aliases", []))
        aliases.add(category.slug)
        if category.special_start_param:
            aliases.add(category.special_start_param)
        if value in aliases:
            return category
    if categories:
        return categories[0]
    raise LookupError("No categories available")
