from app.database.models import Category, Plan
from app.utils.telegram import main_menu_keyboard, payment_keyboard, plan_keyboard, support_keyboard


def test_main_menu_uses_inline_keyboard_only():
    keyboard = main_menu_keyboard()
    assert keyboard.inline_keyboard
    labels = [button.text for row in keyboard.inline_keyboard for button in row]
    assert "📂 Categories" in labels
    assert "💳 Pricing" in labels
    assert "🎫 Support" in labels


def test_support_menu_has_no_dead_end():
    keyboard = support_keyboard()
    labels = [button.text for row in keyboard.inline_keyboard for button in row]
    assert "📝 Create Ticket" in labels
    assert "📂 My Tickets" in labels
    assert "⬅ Back" in labels
    assert "🏠 Main Menu" in labels


def test_plan_screen_has_no_qr_before_purchase():
    category = Category(id=1, slug="sinwave", name="Sin Wave", theme="cyberpunk", theme_color="#ff3bd4", welcome_message="", animation_text="")
    plan = Plan(id=1, category_id=1, category_slug="sinwave", code="sinwave_1m", name="Wave Pass", label="", amount_paise=79900, features={})
    labels = [button.text for row in plan_keyboard(category, plan).inline_keyboard for button in row]
    assert "💰 Buy Plan" in labels
    assert "🏷 Apply Coupon" in labels
    assert "🎬 View Demos" in labels
    assert "💳 Show QR" not in labels


def test_payment_screen_has_qr_upload_and_cancel_only_after_purchase():
    labels = [button.text for row in payment_keyboard("payment-id", "sinwave").inline_keyboard for button in row]
    assert "💳 Show QR" in labels
    assert "📤 Upload Screenshot" in labels
    assert "✕ Cancel Payment" in labels
    assert "🏠 Main Menu" in labels
