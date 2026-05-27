import uuid
from datetime import datetime, timedelta
from pathlib import Path

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.configs.settings import get_settings
from app.dashboard.deps import audit_dashboard_action, current_admin, enforce_admin_ip, require_permission
from app.database.models import (
    Admin,
    AdminRoleAssignment,
    AggregationPeriod,
    Category,
    Coupon,
    CouponRedemption,
    Invoice,
    LogEntry,
    Payment,
    PaymentReviewNote,
    PaymentStatus,
    Permission,
    Plan,
    PlanDemoLink,
    Role,
    RolePermission,
    ScheduledBroadcast,
    Subscription,
    SubscriptionInstance,
    SubscriptionStatus,
    SupportTicket,
    TicketMessageKind,
    TicketStatus,
    User,
)
from app.database.session import get_session
from app.services.access_service import grant_access, revoke_access
from app.services.analytics import aggregate_period, analytics_series, dashboard_metrics
from app.services.invoice_service import generate_invoice
from app.services.rbac import (
    ADMINS_MANAGE,
    ANALYTICS_VIEW,
    CATEGORIES_MANAGE,
    COUPONS_MANAGE,
    DELIVERY_MANAGE,
    LOGS_VIEW,
    PAYMENTS_APPROVE,
    PAYMENTS_APPROVE_LARGE,
    PAYMENTS_REJECT,
    PLANS_MANAGE,
    ROLES_MANAGE,
    SUPPORT_REPLY,
    VIEW_PAYMENT_SCREENSHOTS,
    VIEW_USERS,
)
from app.services.rbac import admin_has_permission
from app.services.seed import seed_defaults
from app.utils.formatting import human_dt, rupees
from app.services.support import add_admin_reply
from app.utils.security import create_access_token, hash_password, new_csrf_token, verify_password

templates = Jinja2Templates(directory="app/dashboard/templates")
templates.env.filters["rupees"] = rupees
templates.env.filters["human_dt"] = human_dt

router = APIRouter()


def template_response(request: Request, template: str, context: dict, status_code: int = 200) -> HTMLResponse:
    csrf_token = request.cookies.get("csrf_token") or new_csrf_token()
    secure_cookie = get_settings().environment == "production"
    context = {**context, "request": request, "csrf_token": csrf_token}
    response = templates.TemplateResponse(template, context, status_code=status_code)
    response.set_cookie("csrf_token", csrf_token, httponly=True, secure=secure_cookie, samesite="lax", max_age=3600)
    return response


async def ensure_csrf(request: Request) -> None:
    form = await request.form()
    if request.cookies.get("csrf_token") != form.get("csrf_token"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, _ip: None = Depends(enforce_admin_ip)) -> HTMLResponse:
    return template_response(request, "login.html", {"error": None})


@router.post("/login")
async def login(
    request: Request,
    response: Response,
    email: str = Form(...),
    password: str = Form(...),
    session: AsyncSession = Depends(get_session),
    _ip: None = Depends(enforce_admin_ip),
):
    await ensure_csrf(request)
    await seed_defaults(session)
    now = datetime.utcnow()
    admin = await session.scalar(select(Admin).where(Admin.email == email.lower().strip(), Admin.is_active.is_(True), Admin.deleted_at.is_(None)))
    locked = bool(admin and admin.locked_until and admin.locked_until > now)
    if locked or not admin or not verify_password(password, admin.password_hash):
        if admin and not locked:
            admin.failed_login_count += 1
            if admin.failed_login_count >= 5:
                admin.locked_until = now + timedelta(minutes=15)
            await session.commit()
        return template_response(request, "login.html", {"error": "Invalid admin credentials or account temporarily locked"}, status_code=401)

    admin.failed_login_count = 0
    admin.locked_until = None
    admin.last_login_at = now
    token = create_access_token(str(admin.id))
    secure_cookie = get_settings().environment == "production"
    redirect = RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)
    redirect.set_cookie("admin_access_token", token, httponly=True, secure=secure_cookie, samesite="lax", max_age=2700)
    redirect.set_cookie("csrf_token", request.cookies.get("csrf_token") or new_csrf_token(), httponly=True, secure=secure_cookie, samesite="lax", max_age=3600)
    await session.commit()
    await audit_dashboard_action(session, request, admin, "admin_login", "Admin logged in")
    return redirect


@router.post("/logout")
async def logout(request: Request) -> RedirectResponse:
    await ensure_csrf(request)
    redirect = RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)
    redirect.delete_cookie("admin_access_token")
    return redirect


@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    admin: Admin = Depends(require_permission(ANALYTICS_VIEW)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    await aggregate_period(session, AggregationPeriod.DAILY)
    metrics = await dashboard_metrics(session)
    revenue_by_category = (
        await session.execute(
            select(Payment.category_slug, func.coalesce(func.sum(Payment.amount_paise), 0))
            .where(Payment.status.in_([PaymentStatus.APPROVED_PENDING_DELIVERY, PaymentStatus.DELIVERED]))
            .group_by(Payment.category_slug)
        )
    ).all()
    latest = (
        await session.scalars(
            select(Payment).options(selectinload(Payment.user), selectinload(Payment.plan)).order_by(Payment.created_at.desc()).limit(12)
        )
    ).all()
    daily = await analytics_series(session, AggregationPeriod.DAILY, limit=14)
    return template_response(
        request,
        "dashboard.html",
        {"admin": admin, "metrics": metrics, "latest": latest, "revenue_by_category": revenue_by_category, "daily": daily},
    )


@router.get("/payments", response_class=HTMLResponse)
async def payments(
    request: Request,
    status_filter: PaymentStatus | None = None,
    page: int = 1,
    admin: Admin = Depends(require_permission(VIEW_PAYMENT_SCREENSHOTS)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    page = max(1, page)
    per_page = 25
    query = select(Payment).options(selectinload(Payment.user), selectinload(Payment.plan)).order_by(Payment.created_at.desc())
    count_query = select(func.count()).select_from(Payment)
    if status_filter:
        query = query.where(Payment.status == status_filter)
        count_query = count_query.where(Payment.status == status_filter)
    total = await session.scalar(count_query)
    rows = (await session.scalars(query.offset((page - 1) * per_page).limit(per_page))).all()
    return template_response(
        request,
        "payments.html",
        {"admin": admin, "payments": rows, "status_filter": status_filter, "page": page, "total": total or 0, "per_page": per_page},
    )


@router.get("/payments/{payment_id}/screenshot")
async def payment_screenshot(
    payment_id: str,
    admin: Admin = Depends(require_permission(VIEW_PAYMENT_SCREENSHOTS)),
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    payment = await session.scalar(select(Payment).where(Payment.id == uuid.UUID(payment_id)))
    if not payment or not payment.screenshot_path or not Path(payment.screenshot_path).exists():
        raise HTTPException(404, "Screenshot not found")
    return FileResponse(payment.screenshot_path)


@router.post("/payments/{payment_id}/approve")
async def approve_payment(
    payment_id: str,
    request: Request,
    admin: Admin = Depends(require_permission(PAYMENTS_APPROVE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    payment = await session.scalar(
        select(Payment).options(selectinload(Payment.user), selectinload(Payment.plan), selectinload(Payment.category)).where(Payment.id == uuid.UUID(payment_id))
    )
    if not payment:
        raise HTTPException(404, "Payment not found")
    if payment.amount_paise >= 500000 and not await admin_has_permission(session, admin, PAYMENTS_APPROVE_LARGE):
        raise HTTPException(403, "Large payment approval requires elevated financial permission")
    now = datetime.utcnow()
    payment.status = PaymentStatus.APPROVED_PENDING_DELIVERY
    payment.reviewed_by_admin_id = admin.id
    payment.reviewed_at = now
    payment.approved_by_admin_id = admin.id
    payment.approved_at = now
    bot = Bot(get_settings().bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        await bot.send_message(payment.user.telegram_id, "Payment approved. Your access is queued for admin delivery and will be sent shortly.")
    finally:
        await bot.session.close()
    await audit_dashboard_action(session, request, admin, "payment_approved_pending_delivery", f"Approved payment {payment_id} for delivery", {"payment_id": payment_id})
    return RedirectResponse("/payments", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/payments/{payment_id}/reject")
async def reject_payment(
    payment_id: str,
    request: Request,
    reason: str = Form(default="Rejected from dashboard"),
    admin: Admin = Depends(require_permission(PAYMENTS_REJECT)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    payment = await session.scalar(select(Payment).options(selectinload(Payment.user)).where(Payment.id == uuid.UUID(payment_id)))
    if not payment:
        raise HTTPException(404, "Payment not found")
    payment.status = PaymentStatus.REJECTED
    payment.reviewed_by_admin_id = admin.id
    payment.reviewed_at = datetime.utcnow()
    payment.verification_report = {**payment.verification_report, "manual_rejection": reason}
    bot = Bot(get_settings().bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        await bot.send_message(payment.user.telegram_id, "Payment rejected after admin review. Please upload a clearer valid screenshot or contact support.")
    finally:
        await bot.session.close()
    await audit_dashboard_action(session, request, admin, "payment_rejected", f"Rejected payment {payment_id}", {"payment_id": payment_id, "reason": reason})
    return RedirectResponse("/payments", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/payments/{payment_id}/notes")
async def add_payment_note(
    payment_id: str,
    request: Request,
    note: str = Form(...),
    admin: Admin = Depends(require_permission(VIEW_PAYMENT_SCREENSHOTS)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    payment_uuid = uuid.UUID(payment_id)
    if not await session.scalar(select(Payment.id).where(Payment.id == payment_uuid)):
        raise HTTPException(404, "Payment not found")
    session.add(PaymentReviewNote(payment_id=payment_uuid, admin_id=admin.id, note=note, is_internal=True))
    await audit_dashboard_action(session, request, admin, "payment_note_added", f"Added review note to {payment_id}", {"payment_id": payment_id})
    return RedirectResponse("/payments", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/deliveries", response_class=HTMLResponse)
async def deliveries_page(
    request: Request,
    admin: Admin = Depends(require_permission(DELIVERY_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    base = select(Payment).options(selectinload(Payment.user), selectinload(Payment.plan)).order_by(Payment.created_at.desc())
    pending = (
        await session.scalars(base.where(Payment.status == PaymentStatus.APPROVED_PENDING_DELIVERY).limit(100))
    ).all()
    delivered = (
        await session.scalars(base.where(Payment.status == PaymentStatus.DELIVERED).limit(100))
    ).all()
    rejected = (
        await session.scalars(base.where(Payment.status == PaymentStatus.REJECTED, Payment.revoked_at.is_not(None)).limit(100))
    ).all()
    return template_response(request, "deliveries.html", {"admin": admin, "pending": pending, "delivered": delivered, "rejected": rejected})


@router.post("/deliveries/{payment_id}/deliver")
async def deliver_access(
    payment_id: str,
    request: Request,
    note: str = Form(default=""),
    admin: Admin = Depends(require_permission(DELIVERY_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    payment = await session.scalar(
        select(Payment)
        .options(selectinload(Payment.user), selectinload(Payment.plan), selectinload(Payment.category))
        .where(Payment.id == uuid.UUID(payment_id))
    )
    if not payment:
        raise HTTPException(404, "Payment not found")
    if payment.status != PaymentStatus.APPROVED_PENDING_DELIVERY:
        raise HTTPException(400, "Only approved pending delivery payments can be delivered")

    bot = Bot(get_settings().bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        subscription, access_code = await grant_access(session, bot, payment, payment.user)
        payment.status = PaymentStatus.DELIVERED
        payment.delivered_by_admin_id = admin.id
        payment.delivered_at = datetime.utcnow()
        payment.delivery_note = note or None
        existing_invoice = await session.scalar(select(Invoice).where(Invoice.payment_id == payment.id))
        if existing_invoice is None:
            await generate_invoice(session, payment, payment.user, subscription.expires_at)
        access_line = f"\nInvite link: {subscription.invite_link}" if subscription.invite_link else "\nInvite delivery is configured manually for this category."
        await bot.send_message(
            payment.user.telegram_id,
            f"<b>Access Delivered</b>\n\nYour payment is complete and access is active.{access_line}\nAccess code: <code>{access_code.code}</code>",
        )
    finally:
        await bot.session.close()
    await audit_dashboard_action(session, request, admin, "access_delivered", f"Delivered access for payment {payment_id}", {"payment_id": payment_id})
    return RedirectResponse("/deliveries", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/deliveries/{payment_id}/resend")
async def resend_access(
    payment_id: str,
    request: Request,
    admin: Admin = Depends(require_permission(DELIVERY_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    payment = await session.scalar(select(Payment).options(selectinload(Payment.user)).where(Payment.id == uuid.UUID(payment_id)))
    if not payment:
        raise HTTPException(404, "Payment not found")
    instance = await session.scalar(
        select(SubscriptionInstance)
        .where(SubscriptionInstance.payment_id == payment.id, SubscriptionInstance.status == SubscriptionStatus.ACTIVE)
        .order_by(SubscriptionInstance.created_at.desc())
        .limit(1)
    )
    if not instance:
        raise HTTPException(404, "No delivered subscription instance found")
    bot = Bot(get_settings().bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        invite = f"\nInvite link: {instance.invite_link}" if instance.invite_link else "\nInvite link is managed manually for this category."
        await bot.send_message(payment.user.telegram_id, f"<b>Access Resent</b>{invite}")
    finally:
        await bot.session.close()
    await audit_dashboard_action(session, request, admin, "access_resent", f"Resent access for payment {payment_id}", {"payment_id": payment_id})
    return RedirectResponse("/deliveries", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/deliveries/{payment_id}/revoke")
async def revoke_delivered_access(
    payment_id: str,
    request: Request,
    reason: str = Form(default="Revoked by admin"),
    admin: Admin = Depends(require_permission(DELIVERY_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    payment = await session.scalar(select(Payment).options(selectinload(Payment.user)).where(Payment.id == uuid.UUID(payment_id)))
    if not payment:
        raise HTTPException(404, "Payment not found")
    bot = Bot(get_settings().bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        await revoke_access(session, bot, payment, payment.user)
        payment.status = PaymentStatus.REJECTED
        payment.revoked_by_admin_id = admin.id
        payment.revoked_at = datetime.utcnow()
        payment.delivery_note = reason
        await bot.send_message(payment.user.telegram_id, "Access has been revoked by admin review. Contact support if you believe this is a mistake.")
    finally:
        await bot.session.close()
    await audit_dashboard_action(session, request, admin, "access_revoked", f"Revoked access for payment {payment_id}", {"payment_id": payment_id, "reason": reason})
    return RedirectResponse("/deliveries", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/users", response_class=HTMLResponse)
async def users(
    request: Request,
    q: str | None = None,
    page: int = 1,
    admin: Admin = Depends(require_permission(VIEW_USERS)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    page = max(1, page)
    per_page = 30
    query = select(User).where(User.deleted_at.is_(None)).order_by(User.created_at.desc())
    count_query = select(func.count()).select_from(User).where(User.deleted_at.is_(None))
    if q:
        condition = User.telegram_id == int(q) if q.isdigit() else User.username.ilike(f"%{q}%")
        query = query.where(condition)
        count_query = count_query.where(condition)
    total = await session.scalar(count_query)
    rows = (await session.scalars(query.offset((page - 1) * per_page).limit(per_page))).all()
    return template_response(request, "users.html", {"admin": admin, "users": rows, "q": q, "page": page, "total": total or 0, "per_page": per_page})


@router.get("/categories", response_class=HTMLResponse)
async def categories(
    request: Request,
    admin: Admin = Depends(require_permission(CATEGORIES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    rows = (await session.scalars(select(Category).where(Category.deleted_at.is_(None)).order_by(Category.sort_order, Category.name))).all()
    return template_response(request, "categories.html", {"admin": admin, "categories": rows})


@router.post("/categories")
async def create_category(
    request: Request,
    slug: str = Form(...),
    name: str = Form(...),
    landing_title: str = Form(default=""),
    landing_description: str = Form(default=""),
    onboarding_message: str = Form(default=""),
    theme: str = Form(default="custom"),
    theme_color: str = Form(default="#fbbf24"),
    custom_button_text: str = Form(default=""),
    demo_bot_url: str | None = Form(default=None),
    demo_bot_link: str | None = Form(default=None),
    special_start_param: str | None = Form(default=None),
    channel_id: str | None = Form(default=None),
    admin: Admin = Depends(require_permission(CATEGORIES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    category = Category(
        slug=slug.strip().lower(),
        category_slug=slug.strip().lower(),
        name=name.strip(),
        landing_title=landing_title.strip() or name.strip(),
        landing_description=landing_description.strip() or None,
        onboarding_message=onboarding_message.strip() or f"Welcome to {name.strip()}.",
        theme=theme.strip(),
        theme_color=theme_color.strip(),
        custom_button_text=custom_button_text.strip() or None,
        demo_bot_url=demo_bot_url or None,
        demo_bot_link=demo_bot_link or demo_bot_url or None,
        special_start_param=(special_start_param or slug).strip().lower(),
        channel_id=int(channel_id) if channel_id else None,
        welcome_message=f"Welcome to {name.strip()}.",
        animation_text=f"Loading {name.strip()}...",
    )
    session.add(category)
    await audit_dashboard_action(session, request, admin, "category_created", f"Created category {slug}", {"slug": slug})
    return RedirectResponse("/categories", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/categories/{category_id}/update")
async def update_category(
    category_id: int,
    request: Request,
    slug: str = Form(...),
    name: str = Form(...),
    landing_title: str = Form(default=""),
    landing_description: str = Form(default=""),
    onboarding_message: str = Form(default=""),
    theme: str = Form(default="custom"),
    theme_color: str = Form(default="#fbbf24"),
    custom_button_text: str = Form(default=""),
    demo_bot_url: str | None = Form(default=None),
    demo_bot_link: str | None = Form(default=None),
    special_start_param: str | None = Form(default=None),
    channel_id: str | None = Form(default=None),
    welcome_message: str = Form(default=""),
    animation_text: str = Form(default=""),
    is_visible: bool = Form(default=False),
    is_active: bool = Form(default=False),
    sort_order: int = Form(default=100),
    admin: Admin = Depends(require_permission(CATEGORIES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    category = await session.get(Category, category_id)
    if not category:
        raise HTTPException(404, "Category not found")
    old_slug = category.slug
    category.slug = slug.strip().lower()
    category.category_slug = category.slug
    category.name = name.strip()
    category.landing_title = landing_title.strip() or category.name
    category.landing_description = landing_description.strip() or None
    category.onboarding_message = onboarding_message.strip() or welcome_message
    category.theme = theme.strip()
    category.theme_color = theme_color.strip()
    category.custom_button_text = custom_button_text.strip() or None
    category.demo_bot_url = demo_bot_url or None
    category.demo_bot_link = demo_bot_link or demo_bot_url or None
    category.special_start_param = (special_start_param or category.slug).strip().lower()
    category.channel_id = int(channel_id) if channel_id else None
    category.welcome_message = welcome_message
    category.animation_text = animation_text
    category.is_visible = is_visible
    category.is_active = is_active
    category.sort_order = sort_order
    plans_for_category = (await session.scalars(select(Plan).where(Plan.category_id == category.id))).all()
    for plan in plans_for_category:
        plan.category_slug = category.slug
    await audit_dashboard_action(session, request, admin, "category_updated", f"Updated category {old_slug}", {"old_slug": old_slug, "new_slug": category.slug})
    return RedirectResponse("/categories", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/categories/{category_id}/banner")
async def upload_category_banner(
    category_id: int,
    request: Request,
    banner: UploadFile = File(...),
    admin: Admin = Depends(require_permission(CATEGORIES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    category = await session.get(Category, category_id)
    if not category:
        raise HTTPException(404, "Category not found")
    if not (banner.content_type or "").startswith("image/"):
        raise HTTPException(400, "Banner must be an image")
    output_dir = Path("storage/category_banners")
    output_dir.mkdir(parents=True, exist_ok=True)
    extension = Path(banner.filename or "banner.jpg").suffix or ".jpg"
    output_path = output_dir / f"{category.slug}-{category.id}{extension}"
    output_path.write_bytes(await banner.read())
    category.banner_path = str(output_path)
    category.welcome_banner = str(output_path)
    await audit_dashboard_action(session, request, admin, "category_banner_uploaded", f"Uploaded banner for {category.slug}", {"category_id": category.id})
    return RedirectResponse("/categories", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/plans", response_class=HTMLResponse)
async def plans(request: Request, admin: Admin = Depends(require_permission(PLANS_MANAGE)), session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    rows = (await session.scalars(select(Plan).options(selectinload(Plan.category), selectinload(Plan.demo_links)).where(Plan.deleted_at.is_(None)).order_by(Plan.category_slug, Plan.sort_order))).all()
    categories = (await session.scalars(select(Category).where(Category.deleted_at.is_(None)).order_by(Category.name))).all()
    return template_response(request, "plans.html", {"admin": admin, "plans": rows, "categories": categories})


@router.post("/plans")
async def create_plan(
    request: Request,
    category_id: int = Form(...),
    code: str = Form(...),
    name: str = Form(...),
    label: str = Form(default=""),
    amount_rupees: int = Form(...),
    duration_days: str | None = Form(default=None),
    discount_percent: int = Form(default=0),
    features: str = Form(default=""),
    is_most_popular: bool = Form(default=False),
    sort_order: int = Form(default=100),
    admin: Admin = Depends(require_permission(PLANS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    category = await session.get(Category, category_id)
    if not category:
        raise HTTPException(404, "Category not found")
    plan = Plan(
        category_id=category.id,
        category_slug=category.slug,
        code=code.strip(),
        name=name.strip(),
        label=label.strip(),
        amount_paise=amount_rupees * 100,
        duration_days=int(duration_days) if duration_days else None,
        discount_percent=discount_percent,
        features={"items": [item.strip() for item in features.splitlines() if item.strip()]},
        is_most_popular=is_most_popular,
        sort_order=sort_order,
    )
    session.add(plan)
    await audit_dashboard_action(session, request, admin, "plan_created", f"Created plan {code}", {"code": code})
    return RedirectResponse("/plans", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/plans/{plan_id}/toggle")
async def toggle_plan(plan_id: int, request: Request, admin: Admin = Depends(require_permission(PLANS_MANAGE)), session: AsyncSession = Depends(get_session)) -> RedirectResponse:
    await ensure_csrf(request)
    plan = await session.get(Plan, plan_id)
    if not plan:
        raise HTTPException(404, "Plan not found")
    plan.is_active = not plan.is_active
    await audit_dashboard_action(session, request, admin, "plan_toggle", f"Toggled plan {plan.code}", {"active": plan.is_active})
    return RedirectResponse("/plans", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/plans/{plan_id}/update")
async def update_plan(
    plan_id: int,
    request: Request,
    category_id: int = Form(...),
    code: str = Form(...),
    name: str = Form(...),
    label: str = Form(default=""),
    amount_rupees: int = Form(...),
    duration_days: str | None = Form(default=None),
    discount_percent: int = Form(default=0),
    features: str = Form(default=""),
    is_most_popular: bool = Form(default=False),
    is_active: bool = Form(default=False),
    sort_order: int = Form(default=100),
    admin: Admin = Depends(require_permission(PLANS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    plan = await session.get(Plan, plan_id)
    category = await session.get(Category, category_id)
    if not plan or not category:
        raise HTTPException(404, "Plan or category not found")
    plan.category_id = category.id
    plan.category_slug = category.slug
    plan.code = code.strip()
    plan.name = name.strip()
    plan.label = label.strip()
    plan.amount_paise = amount_rupees * 100
    plan.duration_days = int(duration_days) if duration_days else None
    plan.discount_percent = discount_percent
    plan.features = {"items": [item.strip() for item in features.splitlines() if item.strip()]}
    plan.is_most_popular = is_most_popular
    plan.is_active = is_active
    plan.sort_order = sort_order
    await audit_dashboard_action(session, request, admin, "plan_updated", f"Updated plan {plan.code}", {"plan_id": plan.id})
    return RedirectResponse("/plans", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/plans/{plan_id}/demos")
async def create_plan_demo(
    plan_id: int,
    request: Request,
    title: str = Form(...),
    url: str = Form(...),
    media_type: str = Form(default="link"),
    preview_video_url: str = Form(default=""),
    instructions: str = Form(default=""),
    sort_order: int = Form(default=100),
    admin: Admin = Depends(require_permission(PLANS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    plan = await session.scalar(select(Plan).where(Plan.id == plan_id, Plan.deleted_at.is_(None)))
    if not plan:
        raise HTTPException(404, "Plan not found")
    session.add(
        PlanDemoLink(
            plan_id=plan.id,
            category_id=plan.category_id,
            title=title.strip(),
            url=url.strip(),
            media_type=media_type.strip() or "link",
            preview_video_url=preview_video_url.strip() or None,
            instructions=instructions.strip() or None,
            sort_order=sort_order,
        )
    )
    await audit_dashboard_action(session, request, admin, "plan_demo_created", f"Created demo for plan {plan.code}", {"plan_id": plan.id})
    return RedirectResponse("/plans", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/plans/demos/{demo_id}/toggle")
async def toggle_plan_demo(
    demo_id: int,
    request: Request,
    admin: Admin = Depends(require_permission(PLANS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    demo = await session.get(PlanDemoLink, demo_id)
    if not demo:
        raise HTTPException(404, "Demo not found")
    demo.is_active = not demo.is_active
    await audit_dashboard_action(session, request, admin, "plan_demo_toggle", f"Toggled demo {demo.title}", {"demo_id": demo.id, "active": demo.is_active})
    return RedirectResponse("/plans", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/coupons", response_class=HTMLResponse)
async def coupons_page(
    request: Request,
    admin: Admin = Depends(require_permission(COUPONS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    coupons = (await session.scalars(select(Coupon).where(Coupon.deleted_at.is_(None)).order_by(Coupon.created_at.desc()).limit(100))).all()
    categories = (await session.scalars(select(Category).where(Category.deleted_at.is_(None)).order_by(Category.name))).all()
    plans = (await session.scalars(select(Plan).where(Plan.deleted_at.is_(None)).order_by(Plan.category_slug, Plan.name))).all()
    redemptions = (
        await session.scalars(select(CouponRedemption).order_by(CouponRedemption.created_at.desc()).limit(50))
    ).all()
    return template_response(request, "coupons.html", {"admin": admin, "coupons": coupons, "categories": categories, "plans": plans, "redemptions": redemptions})


@router.post("/coupons")
async def create_coupon(
    request: Request,
    code: str = Form(...),
    discount_percent: int = Form(default=0),
    flat_discount_rupees: int = Form(default=0),
    min_purchase_rupees: int = Form(default=0),
    category_id: str | None = Form(default=None),
    plan_id: str | None = Form(default=None),
    max_uses: str | None = Form(default=None),
    per_user_limit: int = Form(default=1),
    expires_at: str | None = Form(default=None),
    admin: Admin = Depends(require_permission(COUPONS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    category = await session.get(Category, int(category_id)) if category_id else None
    plan = await session.get(Plan, int(plan_id)) if plan_id else None
    expiry = datetime.fromisoformat(expires_at) if expires_at else None
    session.add(
        Coupon(
            code=code.upper().strip(),
            category_id=category.id if category else None,
            category_slug=category.slug if category else None,
            plan_id=plan.id if plan else None,
            discount_percent=discount_percent,
            flat_discount_paise=flat_discount_rupees * 100,
            min_purchase_paise=min_purchase_rupees * 100,
            max_uses=int(max_uses) if max_uses else None,
            per_user_limit=per_user_limit,
            expires_at=expiry,
        )
    )
    await audit_dashboard_action(session, request, admin, "coupon_created", f"Created coupon {code}", {"code": code})
    return RedirectResponse("/coupons", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/coupons/{coupon_id}/update")
async def update_coupon(
    coupon_id: int,
    request: Request,
    discount_percent: int = Form(default=0),
    flat_discount_rupees: int = Form(default=0),
    min_purchase_rupees: int = Form(default=0),
    category_id: str | None = Form(default=None),
    plan_id: str | None = Form(default=None),
    max_uses: str | None = Form(default=None),
    per_user_limit: int = Form(default=1),
    expires_at: str | None = Form(default=None),
    is_active: bool = Form(default=False),
    admin: Admin = Depends(require_permission(COUPONS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    coupon = await session.get(Coupon, coupon_id)
    if not coupon:
        raise HTTPException(404, "Coupon not found")
    category = await session.get(Category, int(category_id)) if category_id else None
    plan = await session.get(Plan, int(plan_id)) if plan_id else None
    coupon.category_id = category.id if category else None
    coupon.category_slug = category.slug if category else None
    coupon.plan_id = plan.id if plan else None
    coupon.discount_percent = discount_percent
    coupon.flat_discount_paise = flat_discount_rupees * 100
    coupon.min_purchase_paise = min_purchase_rupees * 100
    coupon.max_uses = int(max_uses) if max_uses else None
    coupon.per_user_limit = per_user_limit
    coupon.expires_at = datetime.fromisoformat(expires_at) if expires_at else None
    coupon.is_active = is_active
    await audit_dashboard_action(session, request, admin, "coupon_updated", f"Updated coupon {coupon.code}", {"coupon_id": coupon.id})
    return RedirectResponse("/coupons", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/coupons/{coupon_id}/disable")
async def disable_coupon(
    coupon_id: int,
    request: Request,
    admin: Admin = Depends(require_permission(COUPONS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    coupon = await session.get(Coupon, coupon_id)
    if not coupon:
        raise HTTPException(404, "Coupon not found")
    coupon.is_active = False
    await audit_dashboard_action(session, request, admin, "coupon_disabled", f"Disabled coupon {coupon.code}", {"coupon_id": coupon.id})
    return RedirectResponse("/coupons", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/roles", response_class=HTMLResponse)
async def roles(
    request: Request,
    admin: Admin = Depends(require_permission(ROLES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    roles_rows = (await session.scalars(select(Role).options(selectinload(Role.permissions).selectinload(RolePermission.permission)).where(Role.deleted_at.is_(None)).order_by(Role.name))).all()
    permissions = (await session.scalars(select(Permission).order_by(Permission.group_name, Permission.name))).all()
    admins = (await session.scalars(select(Admin).options(selectinload(Admin.roles).selectinload(AdminRoleAssignment.role)).where(Admin.deleted_at.is_(None)).order_by(Admin.email))).all()
    return template_response(request, "roles.html", {"admin": admin, "roles": roles_rows, "permissions": permissions, "admins": admins})


@router.post("/roles")
async def create_role(
    request: Request,
    name: str = Form(...),
    slug: str = Form(...),
    description: str = Form(default=""),
    admin: Admin = Depends(require_permission(ROLES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    session.add(Role(name=name.strip(), slug=slug.strip().lower(), description=description, is_system=False))
    await audit_dashboard_action(session, request, admin, "role_created", f"Created role {name}", {"slug": slug})
    return RedirectResponse("/roles", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/admins", response_class=HTMLResponse)
async def admins_page(
    request: Request,
    admin: Admin = Depends(require_permission(ADMINS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    rows = (await session.scalars(select(Admin).options(selectinload(Admin.roles).selectinload(AdminRoleAssignment.role)).where(Admin.deleted_at.is_(None)).order_by(Admin.email))).all()
    roles = (await session.scalars(select(Role).where(Role.deleted_at.is_(None), Role.is_active.is_(True)).order_by(Role.name))).all()
    return template_response(request, "admins.html", {"admin": admin, "admins": rows, "roles": roles})


@router.post("/admins")
async def create_admin(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    telegram_id: str | None = Form(default=None),
    role_ids: list[int] = Form(default=[]),
    admin: Admin = Depends(require_permission(ADMINS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    target = Admin(
        email=email.lower().strip(),
        telegram_id=int(telegram_id) if telegram_id else None,
        password_hash=hash_password(password),
    )
    session.add(target)
    await session.flush()
    for role_id in role_ids:
        session.add(AdminRoleAssignment(admin_id=target.id, role_id=role_id))
    await audit_dashboard_action(session, request, admin, "admin_created", f"Created admin {target.email}", {"admin_id": target.id})
    return RedirectResponse("/admins", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/admins/{admin_id}/suspend")
async def suspend_admin(
    admin_id: int,
    request: Request,
    admin: Admin = Depends(require_permission(ADMINS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    target = await session.get(Admin, admin_id)
    if not target:
        raise HTTPException(404, "Admin not found")
    target.is_active = not target.is_active
    await audit_dashboard_action(session, request, admin, "admin_status_changed", f"Toggled admin {target.email}", {"admin_id": target.id, "active": target.is_active})
    return RedirectResponse("/admins", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/tickets", response_class=HTMLResponse)
async def tickets_page(
    request: Request,
    status_filter: TicketStatus | None = None,
    admin: Admin = Depends(require_permission(SUPPORT_REPLY)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    query = select(SupportTicket).options(selectinload(SupportTicket.user), selectinload(SupportTicket.assigned_admin)).where(SupportTicket.deleted_at.is_(None)).order_by(SupportTicket.updated_at.desc())
    if status_filter:
        query = query.where(SupportTicket.status == status_filter)
    tickets = (await session.scalars(query.limit(100))).all()
    admins = (await session.scalars(select(Admin).where(Admin.is_active.is_(True), Admin.deleted_at.is_(None)).order_by(Admin.email))).all()
    return template_response(request, "tickets.html", {"admin": admin, "tickets": tickets, "admins": admins, "status_filter": status_filter})


@router.get("/tickets/{ticket_id}", response_class=HTMLResponse)
async def ticket_detail(
    ticket_id: str,
    request: Request,
    admin: Admin = Depends(require_permission(SUPPORT_REPLY)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    ticket = await session.scalar(
        select(SupportTicket)
        .options(selectinload(SupportTicket.user), selectinload(SupportTicket.messages), selectinload(SupportTicket.assigned_admin))
        .where(SupportTicket.id == uuid.UUID(ticket_id))
    )
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    return template_response(request, "ticket_detail.html", {"admin": admin, "ticket": ticket})


@router.post("/tickets/{ticket_id}/reply")
async def ticket_reply(
    ticket_id: str,
    request: Request,
    body: str = Form(...),
    internal: bool = Form(default=False),
    admin: Admin = Depends(require_permission(SUPPORT_REPLY)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    ticket = await session.scalar(select(SupportTicket).options(selectinload(SupportTicket.user)).where(SupportTicket.id == uuid.UUID(ticket_id)))
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    await add_admin_reply(session, ticket, admin, body, internal)
    await audit_dashboard_action(session, request, admin, "ticket_reply", f"Replied to ticket {ticket_id}", {"ticket_id": ticket_id, "internal": internal})
    if not internal:
        bot = Bot(get_settings().bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
        try:
            await bot.send_message(ticket.user.telegram_id, f"<b>Support replied</b>\n\n{body}")
        finally:
            await bot.session.close()
    return RedirectResponse(f"/tickets/{ticket_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/tickets/{ticket_id}/status")
async def ticket_status(
    ticket_id: str,
    request: Request,
    ticket_status: TicketStatus = Form(...),
    assigned_admin_id: str | None = Form(default=None),
    admin: Admin = Depends(require_permission(SUPPORT_REPLY)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    ticket = await session.get(SupportTicket, uuid.UUID(ticket_id))
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    ticket.status = ticket_status
    ticket.assigned_admin_id = int(assigned_admin_id) if assigned_admin_id else None
    if ticket_status in {TicketStatus.RESOLVED, TicketStatus.CLOSED}:
        ticket.resolved_at = datetime.utcnow()
    await audit_dashboard_action(session, request, admin, "ticket_status_changed", f"Updated ticket {ticket_id}", {"status": ticket_status.value})
    return RedirectResponse("/tickets", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/broadcasts", response_class=HTMLResponse)
async def broadcasts_page(
    request: Request,
    admin: Admin = Depends(require_permission(ADMINS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    broadcasts = (await session.scalars(select(ScheduledBroadcast).order_by(ScheduledBroadcast.created_at.desc()).limit(100))).all()
    categories = (await session.scalars(select(Category).where(Category.deleted_at.is_(None)).order_by(Category.name))).all()
    return template_response(request, "broadcasts.html", {"admin": admin, "broadcasts": broadcasts, "categories": categories})


@router.post("/broadcasts")
async def create_broadcast(
    request: Request,
    title: str = Form(...),
    body: str = Form(...),
    category_id: str | None = Form(default=None),
    scheduled_at: str | None = Form(default=None),
    admin: Admin = Depends(require_permission(ADMINS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    category = await session.get(Category, int(category_id)) if category_id else None
    scheduled_dt = datetime.fromisoformat(scheduled_at) if scheduled_at else None
    session.add(
        ScheduledBroadcast(
            created_by_admin_id=admin.id,
            category_id=category.id if category else None,
            category_slug=category.slug if category else None,
            title=title,
            body=body,
            scheduled_at=scheduled_dt,
        )
    )
    await audit_dashboard_action(session, request, admin, "broadcast_created", f"Created broadcast {title}", {"title": title})
    return RedirectResponse("/broadcasts", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/roles/{role_id}/permissions")
async def update_role_permissions(
    role_id: int,
    request: Request,
    permission_ids: list[int] = Form(default=[]),
    admin: Admin = Depends(require_permission(ROLES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    role = await session.scalar(select(Role).options(selectinload(Role.permissions)).where(Role.id == role_id))
    if not role:
        raise HTTPException(404, "Role not found")
    current = {rp.permission_id: rp for rp in role.permissions}
    wanted = set(permission_ids)
    for permission_id, role_permission in current.items():
        if permission_id not in wanted:
            await session.delete(role_permission)
    for permission_id in wanted - set(current.keys()):
        session.add(RolePermission(role_id=role.id, permission_id=permission_id))
    await audit_dashboard_action(session, request, admin, "role_permissions_updated", f"Updated permissions for {role.name}", {"role_id": role.id})
    return RedirectResponse("/roles", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/roles/{role_id}/update")
async def update_role(
    role_id: int,
    request: Request,
    name: str = Form(...),
    slug: str = Form(...),
    description: str = Form(default=""),
    is_active: bool = Form(default=False),
    admin: Admin = Depends(require_permission(ROLES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    role = await session.get(Role, role_id)
    if not role:
        raise HTTPException(404, "Role not found")
    role.name = name.strip()
    role.slug = slug.strip().lower()
    role.description = description
    role.is_active = is_active
    await audit_dashboard_action(session, request, admin, "role_updated", f"Updated role {role.name}", {"role_id": role.id})
    return RedirectResponse("/roles", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/roles/{role_id}/delete")
async def delete_role(
    role_id: int,
    request: Request,
    admin: Admin = Depends(require_permission(ROLES_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    role = await session.get(Role, role_id)
    if not role:
        raise HTTPException(404, "Role not found")
    if role.is_system:
        raise HTTPException(400, "System roles cannot be deleted")
    role.deleted_at = datetime.utcnow()
    role.is_active = False
    await audit_dashboard_action(session, request, admin, "role_deleted", f"Deleted role {role.name}", {"role_id": role.id})
    return RedirectResponse("/roles", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/admins/{admin_id}/roles")
async def assign_admin_roles(
    admin_id: int,
    request: Request,
    role_ids: list[int] = Form(default=[]),
    admin: Admin = Depends(require_permission(ADMINS_MANAGE)),
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    await ensure_csrf(request)
    target = await session.scalar(select(Admin).options(selectinload(Admin.roles)).where(Admin.id == admin_id))
    if not target:
        raise HTTPException(404, "Admin not found")
    current = {assignment.role_id: assignment for assignment in target.roles}
    wanted = set(role_ids)
    for role_id, assignment in current.items():
        if role_id not in wanted:
            await session.delete(assignment)
    for role_id in wanted - set(current.keys()):
        session.add(AdminRoleAssignment(admin_id=target.id, role_id=role_id))
    await audit_dashboard_action(session, request, admin, "admin_roles_updated", f"Updated roles for {target.email}", {"admin_id": target.id})
    return RedirectResponse("/roles", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/invoices", response_class=HTMLResponse)
async def invoices(request: Request, admin: Admin = Depends(current_admin), session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    rows = (await session.scalars(select(Invoice).order_by(Invoice.created_at.desc()).limit(100))).all()
    return template_response(request, "invoices.html", {"admin": admin, "invoices": rows})


@router.get("/invoices/{invoice_id}/download")
async def download_invoice(invoice_id: str, admin: Admin = Depends(current_admin), session: AsyncSession = Depends(get_session)) -> FileResponse:
    invoice = await session.scalar(select(Invoice).where(Invoice.id == uuid.UUID(invoice_id)))
    if not invoice or not Path(invoice.pdf_path).exists():
        raise HTTPException(404, "Invoice not found")
    return FileResponse(invoice.pdf_path, media_type="application/pdf", filename=f"{invoice.invoice_no}.pdf")


@router.get("/subscriptions", response_class=HTMLResponse)
async def subscriptions(request: Request, admin: Admin = Depends(current_admin), session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    rows = (await session.scalars(select(Subscription).options(selectinload(Subscription.user)).order_by(Subscription.created_at.desc()).limit(100))).all()
    return template_response(request, "subscriptions.html", {"admin": admin, "subscriptions": rows})


@router.get("/logs", response_class=HTMLResponse)
async def logs(request: Request, admin: Admin = Depends(require_permission(LOGS_VIEW)), session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    rows = (await session.scalars(select(LogEntry).order_by(LogEntry.created_at.desc()).limit(200))).all()
    return template_response(request, "logs.html", {"admin": admin, "logs": rows})


@router.get("/exports/payments.csv")
async def export_payments(admin: Admin = Depends(require_permission(VIEW_PAYMENT_SCREENSHOTS)), session: AsyncSession = Depends(get_session)) -> StreamingResponse:
    rows = (await session.scalars(select(Payment).options(selectinload(Payment.user)).order_by(Payment.created_at.desc()).limit(5000))).all()
    body = "payment_id,telegram_id,username,category,amount_paise,status,fraud_score,created_at\n"
    for p in rows:
        body += f"{p.id},{p.user.telegram_id},{p.user.username or ''},{p.category_slug},{p.amount_paise},{p.status.value},{p.fraud_score},{p.created_at.isoformat()}\n"
    return StreamingResponse(iter([body]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=payments.csv"})


@router.get("/api/admin/metrics")
async def api_metrics(admin: Admin = Depends(require_permission(ANALYTICS_VIEW)), session: AsyncSession = Depends(get_session)) -> dict:
    return await dashboard_metrics(session)


@router.get("/api/admin/risk-users")
async def api_risk_users(admin: Admin = Depends(require_permission(VIEW_USERS)), session: AsyncSession = Depends(get_session)) -> list[dict]:
    rows = (await session.scalars(select(User).where(User.risk_score >= 50).order_by(User.risk_score.desc()).limit(100))).all()
    return [
        {
            "telegram_id": row.telegram_id,
            "username": row.username,
            "category": row.category_slug,
            "trust_score": row.trust_score,
            "risk_score": row.risk_score,
        }
        for row in rows
    ]
