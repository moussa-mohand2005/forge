"""Trusted checks; run ONLY inside the existing isolated Docker sandbox."""
import pytest

from subject import clamp


@pytest.mark.parametrize('value,low,high,expected', [
    (-1, 0, 10, 0), (5, 0, 10, 5), (11, 0, 10, 10),
    (0, 0, 10, 0), (10, 0, 10, 10), (-20, -10, -2, -10),
    (-5, -10, -2, -5), (0, -10, -2, -2), (7, 3, 3, 3),
    (1.5, 0.5, 2.5, 1.5), (2.6, 0.5, 2.5, 2.5),
])
def test_interval(value, low, high, expected):
    assert clamp(value, low, high) == expected


@pytest.mark.parametrize('low,high', [(2, 1), (0, -1), (3.5, 3.4)])
def test_inverted_bounds(low, high):
    with pytest.raises(ValueError):
        clamp(0, low, high)
