from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Coupon, CouponRedemption, Plan, User


@dataclass(frozen=True)
class CouponQuote:
    coupon: Coupon
    original_amount_paise: int
    discount_paise: int
    final_amount_paise: int
    message: str


async def validate_coupon(
    session: AsyncSession,
    code: str,
    user: User,
    plan: Plan,
    amount_paise: int,
) -> CouponQuote:
    normalized = code.strip().upper()
    coupon = await session.scalar(
        select(Coupon).where(Coupon.code == normalized, Coupon.deleted_at.is_(None))
    )
    if not coupon or not coupon.is_active:
        raise ValueError("Coupon is inactive or does not exist.")
    now = datetime.utcnow()
    if coupon.expires_at and coupon.expires_at < now:
        raise ValueError("Coupon has expired.")
    if coupon.category_id and coupon.category_id != plan.category_id:
        raise ValueError("Coupon is not valid for this category.")
    if coupon.plan_id and coupon.plan_id != plan.id:
        raise ValueError("Coupon is not valid for this plan.")
    if amount_paise < coupon.min_purchase_paise:
        raise ValueError("Minimum purchase amount not met for this coupon.")
    if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
        raise ValueError("Coupon usage limit reached.")

    user_uses = await session.scalar(
        select(func.count())
        .select_from(CouponRedemption)
        .where(CouponRedemption.coupon_id == coupon.id, CouponRedemption.user_id == user.id)
    )
    if int(user_uses or 0) >= coupon.per_user_limit:
        raise ValueError("You have already used this coupon.")

    percent_discount = int(amount_paise * (coupon.discount_percent / 100))
    discount = min(amount_paise, max(coupon.flat_discount_paise, percent_discount))
    final = max(0, amount_paise - discount)
    return CouponQuote(
        coupon=coupon,
        original_amount_paise=amount_paise,
        discount_paise=discount,
        final_amount_paise=final,
        message=f"Coupon {coupon.code} applied. Discount: ₹{discount / 100:,.0f}",
    )


async def redeem_coupon(
    session: AsyncSession,
    quote: CouponQuote,
    user: User,
    plan: Plan,
    payment_id,
) -> CouponRedemption:
    quote.coupon.used_count += 1
    redemption = CouponRedemption(
        coupon_id=quote.coupon.id,
        user_id=user.id,
        payment_id=payment_id,
        category_id=plan.category_id,
        plan_id=plan.id,
        code=quote.coupon.code,
        original_amount_paise=quote.original_amount_paise,
        discount_paise=quote.discount_paise,
        final_amount_paise=quote.final_amount_paise,
    )
    session.add(redemption)
    await session.flush()
    return redemption

