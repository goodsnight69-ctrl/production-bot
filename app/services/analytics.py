from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AggregationPeriod, AnalyticsAggregate, AnalyticsEvent, Payment, PaymentStatus, Subscription, SubscriptionStatus, User


async def track_event(
    session: AsyncSession,
    event_name: str,
    category_slug: str | None = None,
    user_id: int | None = None,
    amount_paise: int | None = None,
    payload: dict | None = None,
) -> None:
    session.add(
        AnalyticsEvent(
            event_name=event_name,
            category_slug=category_slug,
            user_id=user_id,
            amount_paise=amount_paise,
            payload=payload or {},
        )
    )


async def dashboard_metrics(session: AsyncSession) -> dict:
    approved_statuses = [PaymentStatus.APPROVED_PENDING_DELIVERY, PaymentStatus.DELIVERED]
    revenue = await session.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(Payment.status.in_(approved_statuses)))
    verified = await session.scalar(select(func.count()).select_from(Payment).where(Payment.status.in_(approved_statuses)))
    flagged = await session.scalar(select(func.count()).select_from(Payment).where(Payment.status == PaymentStatus.UNDER_REVIEW, Payment.fraud_score >= 30))
    pending = await session.scalar(select(func.count()).select_from(Payment).where(Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.UNDER_REVIEW])))
    active_subs = await session.scalar(select(func.count()).select_from(Subscription).where(Subscription.status == SubscriptionStatus.ACTIVE))
    new_users = await session.scalar(select(func.count()).select_from(User).where(User.created_at >= datetime.utcnow() - timedelta(days=1)))
    return {
        "revenue_paise": int(revenue or 0),
        "verified_payments": int(verified or 0),
        "flagged_payments": int(flagged or 0),
        "pending_payments": int(pending or 0),
        "active_subscriptions": int(active_subs or 0),
        "new_users_24h": int(new_users or 0),
    }


def period_bounds(period: AggregationPeriod, now: datetime | None = None) -> tuple[datetime, datetime]:
    now = now or datetime.utcnow()
    if period == AggregationPeriod.DAILY:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)
    if period == AggregationPeriod.WEEKLY:
        start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=7)
    if period == AggregationPeriod.MONTHLY:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, end
    start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    return start, start.replace(year=start.year + 1)


async def aggregate_period(session: AsyncSession, period: AggregationPeriod, now: datetime | None = None) -> None:
    start, end = period_bounds(period, now)
    categories = (
        await session.execute(
            select(Payment.category_slug)
            .where(Payment.created_at >= start, Payment.created_at < end)
            .group_by(Payment.category_slug)
        )
    ).scalars().all()
    category_keys: list[str | None] = ["__all__", *categories]

    for category_slug in category_keys:
        filters = [Payment.created_at >= start, Payment.created_at < end]
        user_filters = [User.created_at >= start, User.created_at < end]
        sub_filters = [Subscription.status == SubscriptionStatus.ACTIVE]
        if category_slug and category_slug != "__all__":
            filters.append(Payment.category_slug == category_slug)
            user_filters.append(User.category_slug == category_slug)
            sub_filters.append(Subscription.category_slug == category_slug)

        approved_statuses = [PaymentStatus.APPROVED_PENDING_DELIVERY, PaymentStatus.DELIVERED]
        revenue = await session.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(*filters, Payment.status.in_(approved_statuses)))
        approvals = await session.scalar(select(func.count()).select_from(Payment).where(*filters, Payment.status.in_(approved_statuses)))
        failed = await session.scalar(select(func.count()).select_from(Payment).where(*filters, Payment.status == PaymentStatus.REJECTED))
        fraud = await session.scalar(select(func.count()).select_from(Payment).where(*filters, Payment.status == PaymentStatus.UNDER_REVIEW, Payment.fraud_score >= 30))
        refunds = await session.scalar(select(func.count()).select_from(Payment).where(*filters, Payment.status == PaymentStatus.REFUNDED))
        new_users = await session.scalar(select(func.count()).select_from(User).where(*user_filters))
        active_subs = await session.scalar(select(func.count()).select_from(Subscription).where(*sub_filters))

        stmt = insert(AnalyticsAggregate).values(
            period=period,
            bucket_start=start,
            bucket_end=end,
            category_slug=category_slug,
            revenue_paise=int(revenue or 0),
            approvals=int(approvals or 0),
            failed_payments=int(failed or 0),
            fraud_attempts=int(fraud or 0),
            new_users=int(new_users or 0),
            renewals=0,
            active_subscriptions=int(active_subs or 0),
            refunds=int(refunds or 0),
            metadata_json={},
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_analytics_aggregate_bucket",
            set_={
                "revenue_paise": stmt.excluded.revenue_paise,
                "approvals": stmt.excluded.approvals,
                "failed_payments": stmt.excluded.failed_payments,
                "fraud_attempts": stmt.excluded.fraud_attempts,
                "new_users": stmt.excluded.new_users,
                "active_subscriptions": stmt.excluded.active_subscriptions,
                "refunds": stmt.excluded.refunds,
                "updated_at": datetime.utcnow(),
            },
        )
        await session.execute(stmt)
    await session.commit()


async def analytics_series(session: AsyncSession, period: AggregationPeriod, limit: int = 12) -> list[AnalyticsAggregate]:
    return (
        await session.scalars(
            select(AnalyticsAggregate)
            .where(AnalyticsAggregate.period == period)
            .order_by(AnalyticsAggregate.bucket_start.desc())
            .limit(limit)
        )
    ).all()
