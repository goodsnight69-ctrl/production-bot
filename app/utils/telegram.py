from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.database.models import Category, Plan, SupportTicket
from app.services.categories import amount_to_rupees


MAIN_MENU = "menu:main"


def nav_row(back_to: str | None = MAIN_MENU) -> list[InlineKeyboardButton]:
    row = []
    if back_to:
        row.append(InlineKeyboardButton(text="⬅ Back", callback_data=back_to))
    row.append(InlineKeyboardButton(text="🏠 Main Menu", callback_data=MAIN_MENU))
    return row


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📂 Categories", callback_data="menu:categories"),
                InlineKeyboardButton(text="💳 Pricing", callback_data="menu:pricing"),
            ],
            [
                InlineKeyboardButton(text="👤 My Plans", callback_data="menu:subscription"),
                InlineKeyboardButton(text="🔄 Renew", callback_data="menu:renew"),
            ],
            [
                InlineKeyboardButton(text="🎫 Support", callback_data="support:menu"),
                InlineKeyboardButton(text="❓ FAQ", callback_data="menu:faq"),
            ],
        ]
    )


def category_select_keyboard(categories: list[Category], back_to: str = MAIN_MENU) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"📂 {category.name}", callback_data=f"cat:{category.slug}")] for category in categories]
    rows.append(nav_row(back_to))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def category_keyboard(category: Category) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📦 Plans", callback_data=f"plans:{category.slug}")],
            [InlineKeyboardButton(text="🎬 Demos", callback_data=f"demos:{category.slug}:1")],
            [InlineKeyboardButton(text="✨ Benefits", callback_data=f"features:{category.slug}")],
            nav_row("menu:categories"),
        ]
    )


def plans_keyboard(category: Category) -> InlineKeyboardMarkup:
    rows = []
    active_plans = sorted([plan for plan in category.plans if plan.is_active and plan.deleted_at is None], key=lambda item: item.sort_order)
    for plan in active_plans:
        suffix = " ⭐" if plan.is_most_popular else ""
        label = plan.label or f"{plan.name} - {amount_to_rupees(plan.amount_paise)}"
        rows.append([InlineKeyboardButton(text=f"{label}{suffix}", callback_data=f"plan:{category.slug}:{plan.code}")])
    rows.append(nav_row(f"cat:{category.slug}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def plan_keyboard(category: Category, plan: Plan, payment_id: str | None = None) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="💰 Buy Plan", callback_data=f"buy:{category.slug}:{plan.code}")],
        [InlineKeyboardButton(text="🏷 Apply Coupon", callback_data=f"coupon:{category.slug}:{plan.code}")],
        [InlineKeyboardButton(text="🎬 View Demos", callback_data=f"plan_demos:{category.slug}:{plan.code}:1")],
    ]
    if payment_id:
        rows.insert(1, [InlineKeyboardButton(text="📷 Upload Payment Screenshot", callback_data=f"payment_help:{payment_id}")])
    rows.append(nav_row(f"plans:{category.slug}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def payment_keyboard(payment_id: str, category_slug: str | None = None) -> InlineKeyboardMarkup:
    back = f"plans:{category_slug}" if category_slug else MAIN_MENU
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💳 Show QR", callback_data=f"payment_qr:{payment_id}")],
            [InlineKeyboardButton(text="📤 Upload Screenshot", callback_data=f"payment_help:{payment_id}")],
            [InlineKeyboardButton(text="✕ Cancel Payment", callback_data=f"payment_cancel:{payment_id}")],
            nav_row(back),
        ]
    )


def payment_submitted_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Screenshot Submitted", callback_data="noop:submitted")],
            [InlineKeyboardButton(text="🏠 Back To Menu", callback_data=MAIN_MENU)],
        ]
    )


def support_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📝 Create Ticket", callback_data="support:create")],
            [InlineKeyboardButton(text="📂 My Tickets", callback_data="support:tickets")],
            nav_row(MAIN_MENU),
        ]
    )


def ticket_keyboard(ticket: SupportTicket) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✍ Reply", callback_data=f"support:reply:{ticket.id}")],
            [InlineKeyboardButton(text="✅ Mark Resolved", callback_data=f"support:resolve:{ticket.id}")],
            nav_row("support:tickets"),
        ]
    )


def plan_summary(category: Category) -> str:
    lines = [f"<b>{category.name}</b>\nChoose your access pass:"]
    active_plans = sorted([plan for plan in category.plans if plan.is_active and plan.deleted_at is None], key=lambda item: item.sort_order)
    for plan in active_plans:
        amount = amount_to_rupees(plan.amount_paise) if plan.amount_paise else "Auto calculated"
        badge = " ⭐ Most Popular" if plan.is_most_popular else ""
        discount = f" · {plan.discount_percent}% off" if plan.discount_percent else ""
        duration = "Lifetime" if plan.duration_days is None else f"{plan.duration_days} days"
        lines.append(f"\n<b>{plan.name}</b>{badge}\n{amount} · {duration}{discount}")
    return "\n".join(lines)
