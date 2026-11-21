from decimal import Decimal

import pytest

from app.services.units import Unit, normalize_quantity


@pytest.mark.parametrize(
    ("qty", "unit", "expected"),
    [
        (1.5, "kg", (Decimal("1500.00"), Unit.g)),
        ("2", "L", (Decimal("2000.00"), Unit.ml)),
        ("33", "cl", (Decimal("330.00"), Unit.ml)),
        ("0,5", "litre", (Decimal("500.00"), Unit.ml)),
        (6, "pièces", (Decimal("6.00"), Unit.unit)),
        (250, "g", (Decimal("250.00"), Unit.g)),
        ("1.005", "g", (Decimal("1.01"), Unit.g)),  # arrondi au centième
    ],
)
def test_normalize(qty, unit, expected):
    assert normalize_quantity(qty, unit) == expected


@pytest.mark.parametrize(
    ("qty", "unit"),
    [(1, "tasse"), (0, "g"), (-2, "kg"), ("abc", "g"), (0.001, "g"), (1, ""), (True, "g"), ("nan", "g")],
)
def test_normalize_rejects(qty, unit):
    with pytest.raises(ValueError):
        normalize_quantity(qty, unit)
