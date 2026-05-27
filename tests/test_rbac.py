from app.services.rbac import DEFAULT_ROLES, PAYMENTS_APPROVE, ROLES_MANAGE, VIEW_USERS


def test_default_roles_have_expected_permissions():
    assert VIEW_USERS in DEFAULT_ROLES["support-agent"]["permissions"]
    assert PAYMENTS_APPROVE in DEFAULT_ROLES["team-lead"]["permissions"]
    assert ROLES_MANAGE in DEFAULT_ROLES["operations-manager"]["permissions"]

