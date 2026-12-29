import re
from typing import Optional

# Indian shorthand units -> multiplier
_UNIT_MULTIPLIERS = [
    (r"\b(?:crores?|cr)\b", 10000000.0),
    (r"\b(?:lakhs?|lacs?)\b|\bl\b", 100000.0),
    (r"\b(?:thousand|k)\b", 1000.0),
]


def parse_amount(value) -> Optional[float]:
    """Converts numbers or strings like '60k', 'Rs. 60,000', '10 lakh', '1.5 cr' into a float."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if num >= 0 else None

    text = str(value).strip().lower().replace(",", "")
    if not text:
        return None

    match = re.search(r"(\d+(?:\.\d+)?)\s*([a-z.]+)?", text)
    if not match:
        return None

    base = float(match.group(1))
    rest = text[match.end(1):]
    multiplier = 1.0
    for pattern, mult in _UNIT_MULTIPLIERS:
        if re.search(pattern, rest):
            multiplier = mult
            break

    result = base * multiplier
    return round(result, 2) if result >= 0 else None


def format_numeric_string(value) -> Optional[str]:
    """Formats a parsed amount as a clean plain string ('294.99') for BigDecimal/JSON consumers."""
    num = parse_amount(value)
    if num is None:
        return None
    if num.is_integer():
        return str(int(num))
    return f"{num:.2f}"
