from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def money(value) -> str:
    """$48,600 for whole dollars, $4.50 when there are cents, −$445 for credits."""
    if value in (None, ""):
        return "—"
    amount = Decimal(value).quantize(Decimal("0.01"))
    sign = "−" if amount < 0 else ""
    amount = abs(amount)
    text = f"{amount:,.0f}" if amount == amount.to_integral_value() else f"{amount:,.2f}"
    return f"{sign}${text}"


@register.filter
def money_short(value) -> str:
    """$48.6K / $1.2M — for tight spaces like board cards."""
    if value in (None, ""):
        return "—"
    amount = float(value)
    if amount >= 1_000_000:
        return f"${amount / 1_000_000:.1f}M".replace(".0M", "M")
    if amount >= 1_000:
        return f"${amount / 1_000:.1f}K".replace(".0K", "K")
    return f"${amount:,.0f}"
