import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from utils.amountUtil import parse_amount

IST = timezone(timedelta(hours=5, minutes=30))


def _extract_near(text: str, keywords: list) -> Optional[str]:
    kw = r"(?:" + "|".join(keywords) + r")"
    # Keyword before amount: "rent of 15k", "15k rent", "rent 15000"
    m = re.search(r"([0-9][0-9,.]*\s*(?:k|thousand|lakh|lac|cr|crore)?)\s*(?:rupees|rs\.?|inr)?[^.;\n]{0,30}?" + kw, text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    m = re.search(kw + r"[^0-9.;\n]{0,30}?([0-9][0-9,.]*\s*(?:k|thousand|lakh|lac|cr|crore)?)", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return None


def _extract_goal_amount(text: str) -> Optional[str]:
    # "car of 10 lakh", "10 lakh car", "goal of 5 lakh"
    m = re.search(
        r"((?:goal|car|bike|house|home|laptop|phone|trip|wedding|vehicle|suv|sedan|bike|buy)[^.;\n]{0,30}?([0-9][0-9,.]*\s*(?:lakh|lac|lakhs|crore|cr|k|thousand|rs\.?|inr)?))",
        text,
        flags=re.IGNORECASE,
    )
    candidates = []
    if m:
        candidates.append(m.group(2).strip())
    m2 = re.search(r"([0-9][0-9,.]*\s*(?:lakh|lac|lakhs|crore|cr))\s*(?:rupees)?\s*(?:for\s+(?:a\s+|my\s+)?)?([a-z ]{0,25})", text, flags=re.IGNORECASE)
    if m2:
        candidates.insert(0, m2.group(1).strip())
    for c in candidates:
        val = parse_amount(c)
        if val is not None and val >= 10000:
            return str(int(val)) if val == int(val) else str(val)
    return None


def regex_parse_budget(text: str) -> Dict[str, Any]:
    clean = str(text or "")
    today = datetime.now(IST).date()

    income_raw = _extract_near(clean, [r"earn\w*", r"income", r"salary", r"make\s+per\s+month", r"per\s+month\s+income"])
    rent_raw = _extract_near(clean, [r"rent"])
    family_raw = _extract_near(clean, [r"parents?", r"family", r"mom", r"dad", r"home\s+transfer", r"send\s+home", r"gives?\s+home", r"send\w*\s+(?:home|parents?)"])

    goal_name = None
    gm = re.search(r"\b(car|bike|scooter|laptop|phone|house|home|trip|vacation|wedding|suv|sedan|bike|motorcycle)\b", clean, flags=re.IGNORECASE)
    if gm:
        word = gm.group(1).lower()
        goal_name = {"bike": "Bike", "scooter": "Scooter", "car": "Car", "laptop": "Laptop", "phone": "Phone", "house": "House", "home": "House", "trip": "Trip", "vacation": "Vacation", "wedding": "Wedding", "suv": "Car", "sedan": "Car", "motorcycle": "Bike"}.get(word, word.capitalize())

    goal_amount = _extract_goal_amount(clean) if goal_name or re.search(r"goal|save|lakh", clean, flags=re.IGNORECASE) else None

    target_date = None
    target_description = None
    if re.search(r"next\s+birthday|my\s+birthday|before\s+birthday", clean, flags=re.IGNORECASE):
        target_description = "next birthday"
        target_date = (today.replace(year=today.year + 1) if not (today.month == 2 and today.day == 29) else today.replace(year=today.year + 1, day=28)).isoformat()
    elif re.search(r"next\s+year", clean, flags=re.IGNORECASE):
        target_description = "next year"
        target_date = today.replace(year=today.year + 1).isoformat()
    elif re.search(r"6\s+months|six\s+months", clean, flags=re.IGNORECASE):
        target_description = "6 months"
        target_date = (today + timedelta(days=183)).isoformat()

    return {
        "monthly_income": income_raw,
        "rent_amount": rent_raw,
        "family_support_amount": family_raw,
        "other_fixed_amount": None,
        "goal_name": goal_name,
        "goal_amount": goal_amount,
        "target_date": target_date,
        "target_description": target_description,
    }
