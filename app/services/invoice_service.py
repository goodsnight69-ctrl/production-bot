from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from sqlalchemy.ext.asyncio import AsyncSession

from app.configs.settings import get_settings
from app.database.models import Category, Invoice, Payment, Plan, User
from app.services.categories import get_category
from app.utils.formatting import human_dt, rupees


def _palette(category: Category) -> tuple:
    if category.theme == "cyberpunk":
        return colors.HexColor("#1b102b"), colors.HexColor(category.theme_color or "#ff3bd4"), colors.HexColor("#70f3ff")
    if category.theme == "meme_premium":
        return colors.HexColor("#111827"), colors.HexColor(category.theme_color or "#22c55e"), colors.HexColor("#facc15")
    return colors.HexColor("#050505"), colors.HexColor(category.theme_color or "#d4af37"), colors.HexColor("#ffffff")


async def generate_invoice(session: AsyncSession, payment: Payment, user: User, expires_at: datetime | None) -> Invoice:
    settings = get_settings()
    category = await get_category(session, payment.category_slug)
    plan = await session.get(Plan, payment.plan_id) if payment.plan_id else None
    now = datetime.utcnow()
    invoice_no = f"{category.slug.upper()}-{now.strftime('%Y%m%d')}-{str(payment.id)[:8].upper()}"
    output_dir = Path(settings.invoice_storage_dir) / category.slug
    output_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = output_dir / f"{invoice_no}.pdf"

    bg, accent, text_color = _palette(category)
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    width, height = A4
    c.setFillColor(bg)
    c.rect(0, 0, width, height, fill=1)
    c.setFillColor(accent)
    c.rect(0, height - 32 * mm, width, 32 * mm, fill=1)
    c.setFillColor(colors.black if category.theme != "luxury" else colors.white)
    c.setFont("Helvetica-Bold", 24)
    c.drawString(22 * mm, height - 20 * mm, category.name)

    c.setFillColor(text_color)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(22 * mm, height - 48 * mm, "Payment Invoice")
    c.setFont("Helvetica", 10)
    lines = [
        ("Invoice ID", invoice_no),
        ("Username", f"@{user.username}" if user.username else "N/A"),
        ("Telegram ID", str(user.telegram_id)),
        ("Plan", plan.name if plan else "Custom"),
        ("Amount", rupees(payment.amount_paise)),
        ("Payment Reference", payment.reference_id or "Not detected"),
        ("Issued", human_dt(now)),
        ("Expiry", human_dt(expires_at)),
        ("QR Verification", f"AI confidence {float(payment.ai_confidence or 0):.2%}; risk {payment.risk_level.value}"),
    ]
    y = height - 65 * mm
    for label, value in lines:
        c.setFillColor(accent)
        c.drawString(24 * mm, y, label)
        c.setFillColor(text_color)
        c.drawString(78 * mm, y, value)
        y -= 9 * mm
    c.setFillColor(text_color)
    c.setFont("Helvetica", 8)
    c.drawString(22 * mm, 24 * mm, "Terms: access links are private, single-use where supported, and subject to anti-abuse enforcement.")
    c.save()

    invoice = Invoice(
        invoice_no=invoice_no,
        payment_id=payment.id,
        user_id=user.id,
        category_id=category.id,
        category_slug=category.slug,
        amount_paise=payment.amount_paise,
        pdf_path=str(pdf_path),
        metadata_json={"theme": category.theme, "expires_at": expires_at.isoformat() if expires_at else None},
    )
    session.add(invoice)
    await session.flush()
    return invoice
