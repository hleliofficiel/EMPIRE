"""Money helpers. All internal amounts are integer cents."""
from __future__ import annotations


def to_cents(amount: float | int | str) -> int:
    return int(round(float(amount) * 100))


def from_cents(cents: int) -> float:
    return round(cents / 100, 2)


def format_cents(cents: int, currency: str = "USD") -> str:
    return f"{from_cents(cents):,.2f} {currency}"


def parse_amount(text: str) -> int:
    """Accept '12.50', '12,50', '$12.50' or '1250c' and return cents."""
    cleaned = text.strip().replace("$", "").replace(",", "")
    if cleaned.lower().endswith("c"):
        return int(float(cleaned[:-1]))
    return to_cents(cleaned)
