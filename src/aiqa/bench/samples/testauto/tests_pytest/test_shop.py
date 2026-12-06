import pytest
from shop import can_checkout, price_with_discount, shipping, stock_after


def test_discount_valid():
    assert price_with_discount(100, 20) == 80


def test_discount_invalid():
    with pytest.raises(ValueError):
        price_with_discount(100, 60)


def test_shipping_boundary_50():  # finds B1
    assert shipping(50) == 0.0


def test_checkout_needs_login():  # finds B2
    assert can_checkout(2, False) is False


def test_stock_after_order():  # finds B3
    assert stock_after(10, 3) == 7


def test_stock_not_enough():
    with pytest.raises(ValueError):
        stock_after(1, 2)
