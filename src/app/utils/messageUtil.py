import re


class MessageUtil:
    def isBankSms(self, message):
        words_to_search = ["spent", "card", "bank", "debited", "credited", "upi", "txn", "transaction"]
        pattern = r'\b(?:' + '|'.join(re.escape(word) for word in words_to_search) + r')\b'
        return bool(re.search(pattern, str(message), flags=re.IGNORECASE))