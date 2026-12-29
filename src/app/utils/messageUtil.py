import re


class MessageUtil:
    BANK_KEYWORDS = [
        "spent", "spend", "card", "bank", "a/c", "ac ", "debited", "credited", "credit",
        "upi", "txn", "transaction", "paid", "received", "paytm", "phonepe", "gpay",
        "google pay", "bhim", "imps", "neft", "rtgs", "refund", "withdrawn", "deducted",
    ]

    def isBankSms(self, message):
        text = str(message)
        # Never ingest our own peer reminder SMS messages as bank transactions
        lowered = text.lower()
        if "u still need to pay" in lowered or "- expensetracker" in lowered or lowered.startswith("hi ") and "reminder" in lowered:
            return False
        has_amount = bool(re.search(r"(inr|rs\.?|₹)\s*\d+|\d+(?:\.\d+)?\s*(inr|rs\.?)", text, flags=re.IGNORECASE))
        words_pattern = r"(?:" + "|".join(re.escape(w) for w in self.BANK_KEYWORDS) + r")"
        has_keyword = bool(re.search(words_pattern, text, flags=re.IGNORECASE))

        is_otp_only = bool(re.search(r"\botp\b|one[\s-]*time\s*password|verification\s*code", text, flags=re.IGNORECASE))
        has_spend_signal = bool(re.search(r"debited|spent|credited|paid\s+(?:to|using)|received", text, flags=re.IGNORECASE))
        if is_otp_only and not has_spend_signal:
            return False

        return has_keyword and (has_amount or re.search(r"txn|transaction", text, flags=re.IGNORECASE))
