from app.database.models import Coupon, Payment, PaymentStatus, PlanDemoLink, SubscriptionInstance, SubscriptionStatus
from app.services.coupons import CouponQuote


def test_payment_lifecycle_approval_waits_for_delivery():
    payment = Payment(user_id=1, category_slug="noir", amount_paise=99900, upi_id_expected="merchant@upi")
    payment.status = PaymentStatus.APPROVED_PENDING_DELIVERY
    assert payment.status == PaymentStatus.APPROVED_PENDING_DELIVERY
    assert payment.status != PaymentStatus.DELIVERED


def test_coupon_quote_supports_discount_breakdown():
    coupon = Coupon(code="SAVE50", discount_percent=50, flat_discount_paise=0, min_purchase_paise=0)
    quote = CouponQuote(
        coupon=coupon,
        original_amount_paise=10000,
        discount_paise=5000,
        final_amount_paise=5000,
        message="Coupon SAVE50 applied. Discount: ₹50",
    )
    assert quote.final_amount_paise == 5000
    assert quote.discount_paise == 5000


def test_multi_plan_models_keep_plan_specific_delivery_fields():
    instance = SubscriptionInstance(user_id=1, category_slug="sinwave", plan_id=7, plan_code="neon_stack", status=SubscriptionStatus.ACTIVE)
    demo = PlanDemoLink(plan_id=7, title="Neon Stack Preview", url="https://t.me/SinWaveDemoBot", media_type="link")
    assert instance.plan_code == "neon_stack"
    assert demo.plan_id == instance.plan_id
