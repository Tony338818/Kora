from pydantic import BaseModel, Field
from decimal import Decimal
from datetime import datetime

from schema.db_schema import TransactionType


class TransactionItemCreate(BaseModel):
    product_name: str = Field(min_length=2)
    quantity: int = Field(gt=0)

    unit_price: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=2
    )


class TransactionCreate(BaseModel):
    transaction_type: TransactionType

    items: list[TransactionItemCreate] = Field(
        min_length=1
    )

    description: str | None = None
    transaction_date: datetime | None = None


class TransactionUpdate(BaseModel):
    transaction_type: TransactionType | None = None

    items: list[TransactionItemCreate] | None = Field(
        default=None,
        min_length=1
    )

    description: str | None = None
    transaction_date: datetime | None = None