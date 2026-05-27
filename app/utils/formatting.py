from datetime import datetime


def rupees(amount_paise: int) -> str:
    return f"₹{amount_paise / 100:,.0f}"


def human_dt(value: datetime | None) -> str:
    if value is None:
        return "Lifetime"
    return value.strftime("%d %b %Y, %I:%M %p")

