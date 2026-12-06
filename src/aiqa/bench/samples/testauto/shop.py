"""Tiny shop logic with 3 planted bugs (B1-B3) for the test automation benchmark."""


def price_with_discount(price: float, percent: int) -> float:
    if percent < 0 or percent > 50:
        raise ValueError("discount out of range")
    return round(price * (1 - percent / 100), 2)


def shipping(total: float) -> float:
    return 0.0 if total > 50 else 4.99  # B1: free shipping should start at 50 (>=)


def can_checkout(items: int, logged_in: bool) -> bool:
    return items > 0 or logged_in  # B2: should be "and"


def stock_after(stock: int, ordered: int) -> int:
    if ordered > stock:
        raise ValueError("not enough stock")
    return stock - ordered + 1  # B3: off by one
