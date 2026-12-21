"""National Provider Identifier check digit (Luhn with the 80840 prefix)."""

from __future__ import annotations


def is_valid_npi(npi: str) -> bool:
    if len(npi) != 10 or not npi.isdigit() or npi[0] not in "12":
        return False
    digits = [int(d) for d in "80840" + npi[:-1]]
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 0:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return (10 - total % 10) % 10 == int(npi[-1])


def with_check_digit(first_nine: str) -> str:
    for d in range(10):
        if is_valid_npi(first_nine + str(d)):
            return first_nine + str(d)
    raise ValueError("no check digit")  # pragma: no cover
