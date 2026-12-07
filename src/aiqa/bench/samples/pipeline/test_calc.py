import pytest

from calc import add, is_adult


def test_add():
    assert add(2, 3) == 5


@pytest.mark.parametrize("age,adult", [(17, False), (18, True), (19, True)])
def test_is_adult_boundaries(age, adult):
    assert is_adult(age) is adult


def test_negative_age():
    with pytest.raises(ValueError):
        is_adult(-1)
