import re
from datetime import datetime, timedelta, timezone

from utils.messageUtil import MessageUtil
from utils.amountUtil import format_numeric_string, parse_amount
from utils.regexSms import extract_amount, extract_merchant
from utils.budgetTextUtil import regex_parse_budget
from service.llmService import LLMService

IST = timezone(timedelta(hours=5, minutes=30))

ALLOWED_CATEGORIES = [
    "Travel", "Food", "Groceries", "Shopping", "Bills", "Entertainment", "Health", "Transfer", "Other"
]

CATEGORY_KEYWORDS = {
    "Travel": ["rapido", "uber", "ola", "metro", "irctc", "train", "redbus", "bus", "flight", "indigo", "petrol", "fuel", "hpcl", "parking", "fastag"],
    "Food": ["zomato", "swiggy", "restaurant", "cafe", "coffee", "dominos", "pizza", "burger", "mcdonald", "kfc", "dhaba", "kitchen", "bakery", "barbeque", "lunch", "dinner", "canteen", "tiffin"],
    "Groceries": ["bigbasket", "blinkit", "zepto", "instamart", "dmart", "grocery", "supermarket", "provisions", "more retail"],
    "Shopping": ["amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "mall", "shopping", "retail", "fashion"],
    "Bills": ["airtel", "jio", "vodafone", "electricity", "bescom", "recharge", "bill", "broadband", "wifi", "dth", "tata power", "utility", "mobile"],
    "Entertainment": ["netflix", "prime video", "hotstar", "spotify", "movie", "pvr", "inox", "cinema", "bookmyshow"],
    "Health": ["pharmacy", "apollo", "medplus", "doctor", "hospital", "clinic", "1mg", "pharmeasy", "medical"],
}

PLATFORM_PATTERNS = [
    (r"phonepe", "PhonePe"),
    (r"paytm", "Paytm"),
    (r"google\s*pay|gpay", "Google Pay"),
    (r"\bbhim\b", "BHIM"),
    (r"amazon\s*pay", "Amazon Pay"),
    (r"icici", "ICICI Bank"),
    (r"hdfc", "HDFC Bank"),
    (r"state\s+bank|\bsbi\b", "SBI"),
    (r"axis\s+bank", "Axis Bank"),
    (r"kotak", "Kotak Bank"),
    (r"bob\b|bank\s+of\s+baroda", "Bank of Baroda"),
    (r"pnb\b|punjab\s+national", "PNB"),
    (r"idfc", "IDFC First Bank"),
    (r"canara", "Canara Bank"),
    (r"credit\s+card", "Credit Card"),
]


def normalize_platform(platform, raw_message=""):
    text = f"{raw_message} {platform or ''}"
    for pattern, label in PLATFORM_PATTERNS:
        if re.search(pattern, text, flags=re.IGNORECASE):
            return label
    if platform and str(platform).strip():
        cleaned = str(platform).strip()
        return cleaned if len(cleaned) <= 40 else "Bank"
    return "Bank"


def infer_category(merchant, message=""):
    haystack = f"{merchant or ''} {message or ''}".lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(k in haystack for k in keywords):
            return category
    return "Other"


class MessageService:
    def __init__(self):
        self.messageUtil = MessageUtil()
        self.llmService = LLMService()

    def _finalize_expense(self, data, message, default_type="debit"):
        amount = format_numeric_string(data.get("amount"))
        if not amount or float(amount) <= 0:
            return None

        raw_type = str(data.get("transaction_type") or default_type).strip().lower()
        transaction_type = "credit" if raw_type in ("credit", "cr", "in", "received") else "debit"

        # Guardrail: explicit SMS direction words beat model mistakes
        if re.search(r"\b(credited|received\s+from|refund|cash\s+deposit)\b", str(message), flags=re.IGNORECASE) and not re.search(r"\bdebited\b", str(message), flags=re.IGNORECASE):
            transaction_type = "credit"
        elif re.search(r"\b(debited|spent)\b", str(message), flags=re.IGNORECASE):
            transaction_type = "debit"

        category = data.get("category") if data.get("category") in ALLOWED_CATEGORIES else None
        if category in (None, "Other"):
            category = infer_category(data.get("merchant"), message)
        if transaction_type == "credit" and category == "Other":
            category = "Transfer"

        currency = (data.get("currency") or "INR").strip().upper()
        merchant = (data.get("merchant") or ("Money received" if transaction_type == "credit" else "Unknown merchant")).strip()

        result = dict(data)
        result.update({
            "amount": amount,
            "merchant": merchant,
            "currency": currency,
            "transaction_type": transaction_type,
            "platform": normalize_platform(data.get("platform"), message),
            "category": category,
        })
        return result

    def _regex_fallback(self, message):
        amount = extract_amount(message)
        if not amount:
            return None
        txn_type = "credit" if re.search(r"credited|received\s+from|refund", message, flags=re.IGNORECASE) and not re.search(r"debited", message, flags=re.IGNORECASE) else "debit"
        merchant = extract_merchant(message, txn_type)
        return self._finalize_expense(
            {
                "amount": amount,
                "merchant": merchant,
                "currency": "USD" if re.search(r"\$|usd", message, flags=re.IGNORECASE) else "INR",
                "transaction_type": txn_type,
                "platform": None,
                "category": None,
            },
            message,
            txn_type,
        )

    def process_message(self, message):
        if not self.messageUtil.isBankSms(message):
            return None

        try:
            extracted = self.llmService.runLLM(message)
            data = extracted.model_dump() if extracted is not None else {}
            finalized = self._finalize_expense(data, message)
            if finalized is not None:
                finalized["extraction_method"] = "groq"
                return finalized
        except Exception as exc:
            print(f"Groq extraction failed, using local parser: {exc}")

        fallback = self._regex_fallback(message)
        if fallback is not None:
            fallback["extraction_method"] = "local"
        return fallback

    def parse_budget_text(self, text, birthday=None):
        extracted = {}
        try:
            llm_res = self.llmService.runBudgetText(text)
            extracted = llm_res.model_dump() if llm_res is not None else {}
        except Exception as exc:
            print(f"Budget LLM parse failed, using regex fallback: {exc}")

        fallback = regex_parse_budget(text)
        merged = {}
        for key in (
            "monthly_income", "rent_amount", "family_support_amount", "other_fixed_amount",
            "goal_name", "goal_amount", "target_date", "target_description",
        ):
            merged[key] = extracted.get(key) or fallback.get(key)

        # Normalize numeric amounts to clean integer/float strings
        for amount_key in ("monthly_income", "rent_amount", "family_support_amount", "other_fixed_amount", "goal_amount"):
            num = parse_amount(merged.get(amount_key))
            merged[amount_key] = round(num, 2) if num is not None else 0.0

        merged["goal_name"] = (str(merged["goal_name"]).strip() if merged.get("goal_name") else None)
        if not merged["goal_name"] and merged["goal_amount"]:
            merged["goal_name"] = "Goal"

        # Resolve target_date
        today = datetime.now(IST).date()
        target_date = None
        raw_td = str(merged.get("target_date") or "").strip()[:10]
        if re.match(r"^\d{4}-\d{2}-\d{2}$", raw_td):
            try:
                candidate = datetime.strptime(raw_td, "%Y-%m-%d").date()
                if candidate > today:
                    target_date = candidate.isoformat()
            except ValueError:
                pass

        desc = str(merged.get("target_description") or "").lower()
        # Prefer the real next birthday from an explicit birthday (MM-DD or YYYY-MM-DD) over a guessed date
        if "birthday" in desc and birthday and str(birthday).strip():
            raw_td = ""
            target_date = None
        if not target_date and ("birthday" in desc or (not raw_td and birthday)):
            bday_str = str(birthday or "").strip()
            parts = bday_str.split("-")
            try:
                if len(parts) == 2:
                    m, d = int(parts[0]), int(parts[1])
                elif len(parts) == 3:
                    m, d = int(parts[1]), int(parts[2])
                else:
                    m, d = today.month, today.day
                cand = datetime(today.year, m, d).date()
                if cand <= today:
                    cand = datetime(today.year + 1, m, d).date()
                target_date = cand.isoformat()
            except ValueError:
                pass

        if not target_date:
            if "6 month" in desc or "six month" in desc:
                target_date = (today + timedelta(days=183)).isoformat()
            elif "next year" in desc:
                target_date = today.replace(year=today.year + 1).isoformat()
            else:
                try:
                    target_date = today.replace(year=today.year + 1).isoformat()
                except ValueError:
                    target_date = (today + timedelta(days=365)).isoformat()

        merged["target_date"] = target_date
        return merged
