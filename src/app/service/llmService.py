import os
from datetime import date, datetime

from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

from service.Expense import BudgetTextExtraction, Expense, FinancialAdvice


class LLMService:
    def __init__(self):
        load_dotenv()
        self.api_key = os.getenv("GROQ_API_KEY")
        self.model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        self.llm = ChatGroq(
            api_key=self.api_key,
            model=self.model,
            temperature=0,
            request_timeout=45,
            max_retries=1,
        )

        self.expensePrompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "You are an expert financial SMS extraction algorithm for Indian and international payment SMS "
                    "(banks, credit cards, UPI, PhonePe, Paytm, Google Pay, BHIM, IMPS, NEFT). "
                    "Only extract relevant information. Return null for unknown fields. "
                    "Rules: "
                    "1) transaction_type='debit' if the user spent/paid/debited money (spent, debited, paid, deducted, withdrawn, transaction of). "
                    "2) transaction_type='credit' if money came INTO the user's account (credited, received, refund, cash deposited, transferred to your account). "
                    "For credits, put the sender name into 'merchant' if mentioned. "
                    "3) amount must contain ONLY digits and decimal point (no currency symbols or commas), e.g. '294.99'. "
                    "4) currency defaults to 'INR' (convert Rs., INR, ₹ to INR; $ to USD). "
                    "5) platform: detect PhonePe, Paytm, Google Pay (GPay), BHIM, Amazon Pay, or the bank name (e.g. 'ICICI Bank', 'HDFC Bank', 'SBI'), or 'Credit Card' if only card brand is mentioned. Use 'Bank' if unknown. "
                    "6) category: pick the single best fit from Travel, Food, Groceries, Shopping, Bills, Entertainment, Health, Transfer, Other. "
                    "Examples: Rapido/Uber/Ola/Metro -> Travel; Zomato/Swiggy/restaurant/coffee -> Food; BigBasket/Blinkit/ grocery -> Groceries; Amazon/Flipkart/Myntra -> Shopping; electricity/recharge/Jio/Airtel -> Bills; salary/parent transfer between accounts -> Transfer.",
                ),
                ("human", "{text}"),
            ]
        )
        self.runnable = self.expensePrompt | self.llm.with_structured_output(schema=Expense)

        self.budgetPrompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "Extract personal finance budget details from the user's sentence. Today's date is {today}. "
                    "Return numbers as plain numeric strings (e.g. '60000'), but you may keep shorthand if unsure. "
                    "Map 'sent to parents', 'give home', 'family' to family_support_amount. "
                    "Map 'rent' to rent_amount. Map other monthly fixed costs (EMI, bills) to other_fixed_amount (sum them). "
                    "Extract the savings goal item into goal_name (e.g. 'Car') and its total price into goal_amount "
                    "('10 lakh' = 1000000, '1.5 crore' = 15000000). "
                    "If a relative target is given (like 'next birthday', 'next year', 'by Diwali'), fill target_description and "
                    "set target_date to a concrete YYYY-MM-DD date (for 'next birthday' without a known birthday, use today plus 1 year). "
                    "Return null for fields not mentioned in the sentence (do NOT invent income).",
                ),
                ("human", "{text}"),
            ]
        )
        self.budgetRunnable = self.budgetPrompt | self.llm.with_structured_output(schema=BudgetTextExtraction)

        self.planPrompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "You are a practical, empathetic Indian personal finance coach. "
                    "Write clear, warm, plain-English advice (no markdown symbols like ** or #). "
                    "Always write amounts using 'Rs. ' (for example Rs. 1500) and NEVER use the rupee symbol character. "
                    "CRITICAL RULES: "
                    "- Protect NECESSARY expenses (commute like Rapido/Uber to office, weekday office lunch, groceries, rent, bills). "
                    "Never suggest cutting essential commute or basic meals. "
                    "- Focus savings suggestions on DISCRETIONARY spending: weekend dining/outing, shopping, food delivery luxuries, subscriptions, impulse buys. "
                    "- Respect the computed budget numbers given in the input (monthly_spend_budget, daily_budget, monthly_goal_savings). "
                    "- Make weekend_tips specific (e.g. cap weekend eating out to Rs X, cook one meal at home, use public transport for weekend trips). "
                    "- Suggest realistic monthly limits for the flexible categories the user actually spends on.",
                ),
                ("human", "{text}"),
            ]
        )
        self.planRunnable = self.planPrompt | self.llm.with_structured_output(schema=FinancialAdvice)

    def runLLM(self, message):
        return self.runnable.invoke({"text": message})

    def runBudgetText(self, text):
        from datetime import timedelta, timezone
        ist = timezone(timedelta(hours=5, minutes=30))
        today = datetime.now(ist).strftime("%Y-%m-%d")
        return self.budgetRunnable.invoke({"text": text, "today": today})

    def runFinancialAdvice(self, context):
        import json

        return self.planRunnable.invoke({"text": json.dumps(context, indent=2)})
