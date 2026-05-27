from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import Admin, AdminRoleAssignment, Permission, Role, RolePermission


VIEW_USERS = "users.view"
VIEW_PAYMENT_SCREENSHOTS = "payments.screenshots.view"
SUPPORT_REPLY = "support.reply"
ISSUE_LOG_CREATE = "issues.create"
PAYMENTS_APPROVE = "payments.approve"
PAYMENTS_APPROVE_LARGE = "payments.approve.large"
PAYMENTS_REJECT = "payments.reject"
FRAUD_ESCALATE = "fraud.escalate"
FRAUD_OVERRIDE = "fraud.override"
AGENTS_MANAGE = "admins.support.manage"
ADMINS_MANAGE = "admins.manage"
ROLES_MANAGE = "roles.manage"
PERMISSIONS_MANAGE = "permissions.manage"
ANALYTICS_VIEW = "analytics.view"
CATEGORIES_MANAGE = "categories.manage"
PLANS_MANAGE = "plans.manage"
SETTINGS_MANAGE = "settings.manage"
LOGS_VIEW = "logs.view"
DASHBOARD_CUSTOMIZE = "dashboard.customize"
FINANCIAL_APPROVE = "financial.approve"
DELIVERY_MANAGE = "delivery.manage"
COUPONS_MANAGE = "coupons.manage"
REFUNDS_MANAGE = "refunds.manage"
FRAUD_REVIEW = "fraud.review"


@dataclass(frozen=True)
class PermissionSeed:
    code: str
    name: str
    group_name: str
    description: str


PERMISSIONS: tuple[PermissionSeed, ...] = (
    PermissionSeed(VIEW_USERS, "View users", "Users", "Read user profiles and subscription state."),
    PermissionSeed(VIEW_PAYMENT_SCREENSHOTS, "View payment screenshots", "Payments", "View uploaded screenshots and OCR output."),
    PermissionSeed(SUPPORT_REPLY, "Reply to support tickets", "Support", "Reply to support requests."),
    PermissionSeed(ISSUE_LOG_CREATE, "Create issue logs", "Support", "Create operational issue records."),
    PermissionSeed(PAYMENTS_APPROVE, "Approve or reject payments", "Payments", "Review standard payments."),
    PermissionSeed(PAYMENTS_APPROVE_LARGE, "Approve large payments", "Payments", "Approve payments over configured high-value limits."),
    PermissionSeed(PAYMENTS_REJECT, "Reject payments", "Payments", "Reject invalid payment uploads."),
    PermissionSeed(FRAUD_ESCALATE, "Escalate fraud", "Fraud", "Escalate flagged fraud to operations."),
    PermissionSeed(FRAUD_OVERRIDE, "Fraud override", "Fraud", "Override fraud detector outcomes."),
    PermissionSeed(AGENTS_MANAGE, "Manage support agents", "Admins", "Manage support agent accounts."),
    PermissionSeed(ADMINS_MANAGE, "Manage all admins", "Admins", "Create and edit admin accounts."),
    PermissionSeed(ROLES_MANAGE, "Manage roles", "RBAC", "Create, edit, delete roles."),
    PermissionSeed(PERMISSIONS_MANAGE, "Manage permissions", "RBAC", "Assign permissions to roles."),
    PermissionSeed(ANALYTICS_VIEW, "View analytics", "Analytics", "Access dashboard analytics."),
    PermissionSeed(CATEGORIES_MANAGE, "Manage categories", "Catalog", "Create and configure categories."),
    PermissionSeed(PLANS_MANAGE, "Manage plans", "Catalog", "Create and configure plans."),
    PermissionSeed(SETTINGS_MANAGE, "Manage system settings", "System", "Modify operational settings."),
    PermissionSeed(LOGS_VIEW, "View all logs", "System", "View audit and system logs."),
    PermissionSeed(DASHBOARD_CUSTOMIZE, "Customize dashboard", "System", "Adjust dashboard presentation."),
    PermissionSeed(FINANCIAL_APPROVE, "Financial approval authority", "Finance", "Approve financial exceptions and refunds."),
    PermissionSeed(DELIVERY_MANAGE, "Manage access delivery", "Delivery", "Deliver, resend, and revoke access."),
    PermissionSeed(COUPONS_MANAGE, "Manage coupons", "Coupons", "Create, edit, disable, and audit coupon usage."),
    PermissionSeed(REFUNDS_MANAGE, "Manage refunds", "Finance", "Review and process refunds."),
    PermissionSeed(FRAUD_REVIEW, "Fraud review", "Fraud", "Review fraud queues and suspicious payment signals."),
)


DEFAULT_ROLES: dict[str, dict] = {
    "support-agent": {
        "name": "Support Agent",
        "description": "Frontline support with read-only payment context and issue logging.",
        "permissions": [VIEW_USERS, VIEW_PAYMENT_SCREENSHOTS, SUPPORT_REPLY, ISSUE_LOG_CREATE],
    },
    "team-lead": {
        "name": "Team Lead",
        "description": "Support lead with payment review, escalation, analytics, and catalog moderation.",
        "permissions": [
            VIEW_USERS,
            VIEW_PAYMENT_SCREENSHOTS,
            SUPPORT_REPLY,
            ISSUE_LOG_CREATE,
            PAYMENTS_APPROVE,
            PAYMENTS_REJECT,
            DELIVERY_MANAGE,
            FRAUD_REVIEW,
            FRAUD_ESCALATE,
            AGENTS_MANAGE,
            ANALYTICS_VIEW,
            CATEGORIES_MANAGE,
            PLANS_MANAGE,
        ],
    },
    "operations-manager": {
        "name": "Operations Manager",
        "description": "Full super admin authority across finance, fraud, roles, settings, analytics, and dashboard.",
        "permissions": [permission.code for permission in PERMISSIONS],
    },
}


async def seed_rbac(session: AsyncSession) -> None:
    permission_map: dict[str, Permission] = {}

    for item in PERMISSIONS:
        permission = await session.scalar(
            select(Permission).where(Permission.code == item.code)
        )

        if permission is None:
            permission = Permission(
                code=item.code,
                name=item.name,
                group_name=item.group_name,
                description=item.description,
            )
            session.add(permission)
            await session.flush()
        else:
            permission.name = item.name
            permission.group_name = item.group_name
            permission.description = item.description

        permission_map[item.code] = permission

    result = await session.execute(
        select(Role)
        .options(selectinload(Role.permissions))
    )

    existing_roles = {
        role.slug: role
        for role in result.scalars().unique().all()
    }

    for slug, item in DEFAULT_ROLES.items():
        role = existing_roles.get(slug)

        if role is None:
            role = Role(
                slug=slug,
                name=item["name"],
                description=item["description"],
                is_system=True,
            )
            session.add(role)
            await session.flush()

        role.name = item["name"]
        role.description = item["description"]

        existing_permissions_result = await session.execute(
            select(RolePermission.permission_id).where(
                RolePermission.role_id == role.id
            )
        )

        existing_ids = set(existing_permissions_result.scalars().all())

        for code in item["permissions"]:
            permission = permission_map[code]

            if permission.id not in existing_ids:
                session.add(
                    RolePermission(
                        role_id=role.id,
                        permission_id=permission.id,
                    )
                )

    await session.commit()


async def admin_permission_codes(session: AsyncSession, admin: Admin) -> set[str]:
    rows = (
        await session.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .join(AdminRoleAssignment, AdminRoleAssignment.role_id == Role.id)
            .where(AdminRoleAssignment.admin_id == admin.id, Role.is_active.is_(True), Role.deleted_at.is_(None))
        )
    ).all()
    return set(rows)


async def admin_has_permission(session: AsyncSession, admin: Admin, permission_code: str) -> bool:
    return permission_code in await admin_permission_codes(session, admin)
