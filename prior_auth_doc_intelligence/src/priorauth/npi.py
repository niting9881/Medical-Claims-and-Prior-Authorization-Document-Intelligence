"""National Provider Identifier (NPI) check digit (Luhn with the 80840 prefix), pure Python.

CMS NPI standard: the 10th digit is a Luhn check digit computed over the prefix 80840 plus
the first 9 digits. The prefix contributes a constant 24 to the Luhn sum.
"""

import re


def npi_check_digit(first9: str) -> int:
    if not re.fullmatch(r"[0-9]{9}", first9 or ""):
        raise ValueError("first9 must be exactly 9 digits")
    total = 24
    for i, ch in enumerate(first9):
        d = int(ch)
        if i % 2 == 0:  # positions 1,3,5,7,9 from the left are doubled
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10


def is_valid_npi(npi) -> bool:
    s = re.sub(r"\D", "", str(npi or ""))
    if len(s) != 10 or s[0] not in "12":
        return False
    return npi_check_digit(s[:9]) == int(s[9])


def make_npi(first9: str) -> str:
    return first9 + str(npi_check_digit(first9))
