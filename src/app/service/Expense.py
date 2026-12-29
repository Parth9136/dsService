from typing import List, Optional

from pydantic import BaseModel, Field


class Expense(BaseModel):
    """Transaction extracted from bank, credit-card, PhonePe, Paytm, GPay or UPI SMS."""
    amount: Optional[str] = Field(default=None, description="Numeric transaction amount only, e.g. '294.99'")
    merchant: Optional[str] = Field(default=None, description="Merchant/payee for debits, or sender name for credits")
    currency: Optional[str] = Field(default="INR", description="Currency code, defaults to INR")
    transaction_type: Optional[str] = Field(
        default="debit",
        description="'debit' when money was spent/paid/debited, 'credit' when money was received/credited/refunded into user's account"
    )
    platform: Optional[str] = Field(
        default=None,
        description="Payment platform or bank: PhonePe, Paytm, Google Pay, BHIM, ICICI Bank, HDFC Bank, SBI, Credit Card, etc."
    )
    category: Optional[str] = Field(
        default=None,
        description="One of: Travel, Food, Groceries, Shopping, Bills, Entertainment, Health, Transfer, Other"
    )


class BudgetTextExtraction(BaseModel):
    """Budget details extracted from a natural-language sentence by the user."""
    monthly_income: Optional[str] = Field(default=None, description="Monthly income as text, e.g. '60000' or '60k'")
    rent_amount: Optional[str] = Field(default=None, description="Monthly rent amount, 0 if explicitly none")
    family_support_amount: Optional[str] = Field(default=None, description="Money sent monthly to parents/family")
    other_fixed_amount: Optional[str] = Field(default=None, description="Other monthly fixed commitments like EMI, bills, subscriptions")
    goal_name: Optional[str] = Field(default=None, description="Savings goal item, e.g. 'Car', 'Bike', 'Laptop'")
    goal_amount: Optional[str] = Field(default=None, description="Goal cost, e.g. '1000000' or '10 lakh'")
    target_date: Optional[str] = Field(default=None, description="Target date in YYYY-MM-DD format if exact date is known")
    target_description: Optional[str] = Field(default=None, description="Relative target such as 'next birthday', 'next year', 'December 2027'")


class CategoryLimit(BaseModel):
    category: str
    monthly_limit: float
    reason: str


class FinancialAdvice(BaseModel):
    summary: str = Field(description="2-3 sentence friendly overview of the budget and goal plan")
    monthly_budget_advice: str = Field(description="How to divide monthly money between essentials, fun and goal savings")
    suggestions: List[str] = Field(description="4 to 6 concrete personalized saving tips")
    weekend_tips: List[str] = Field(description="2 to 4 specific tips for weekend spending")
    category_limits: List[CategoryLimit] = Field(description="Suggested monthly spend limits per discretionary category")
