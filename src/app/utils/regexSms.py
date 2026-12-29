import re
from typing import Optional


def extract_amount(text: str) -> Optional[str]:
    # Prefer amounts explicitly attached to currency tokens near action verbs
    patterns = [
        r"(?:rs\.?|inr|₹)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
        r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(?:rs\.?|inr)",
        r"(?:debited|spent|credited|paid|received|deducted|withdrawn)\s+(?:by\s+|for\s+|of\s+|with\s+)?([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            raw = m.group(1).replace(",", "")
            try:
                val = float(raw)
                if val > 0:
                    return str(int(val)) if val.is_integer() else f"{val:.2f}"
            except ValueError:
                continue
    return None


def extract_merchant(text: str, txn_type: str) -> Optional[str]:
    # Patterns like "at TW Coffee Kora on", "to RAHUL SHARMA via", "from RAHUL@UPI on"
    if txn_type == "credit":
        pats = [
            r"(?:from|by)\s+([A-Za-z0-9][A-Za-z0-9 .&'_-]{2,40}?)(?:\s+on|\s+via|\s+to|\s+ref|\s+upi|\s+a/c|\s+ac|\s+in\s+your|\.|,|$)",
        ]
    else:
        pats = [
            r"\b(?:at|to|towards)\s+([A-Za-z0-9][A-Za-z0-9 .&'_-]{2,45}?)(?:\s+on|\s+via|\s+ref|\s+upi|\s+using|\s+through|\s+a/c|\s+ac|\s+trf|\s+txn|\.|,|;|$)",
            r"(?:info|narration)\s*[:-]\s*([A-Za-z0-9][A-Za-z0-9 .&'_-]{2,45}?)(?:\.|,|;|$)",
        ]
    for pat in pats:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            name = m.group(1).strip(" .-_")
            # Filter obvious false captures (card numbers, dates)
            if len(name) >= 3 and not re.fullmatch(r"[\d\sxX*-]+", name):
                if not re.match(r"^(?:your|my|the|bank|account|card|upi|icici|hdfc|sbi)$", name, flags=re.IGNORECASE):
                    return name[:50]
    return None
