from typing import Optional

from pydantic import BaseModel, Field


class Expense(BaseModel):
    """Information about a transaction made on any card/bank SMS."""
    amount: Optional[str] = Field(default=None, description="Expense amount in the transaction")
    merchant: Optional[str] = Field(default=None, description="Merchant/payee name in the transaction")
    currency: Optional[str] = Field(default=None, description="Currency of the transaction")