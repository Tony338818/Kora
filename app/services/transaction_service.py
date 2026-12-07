from collections import defaultdict
from decimal import Decimal

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from pydantic import ValidationError

from schema.db_schema import (
    Products,
    Transactions,
    TransactionItems,
    TransactionType
)

from schema.transactions_schema import (
    TransactionCreate,
    TransactionUpdate
)


class TransactionService:

    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id

    # -----------------------------------------------------
    # Helpers
    # -----------------------------------------------------

    def _normalize_name(self, name: str) -> str:
        return name.strip().lower()

    def _get_product(self, name: str) -> Products:

        product = (
            self.db.query(Products)
            .filter(
                Products.user_id == self.user_id,
                Products.name == self._normalize_name(name)
            )
            .first()
        )

        if not product:
            raise ValueError(
                f"'{name}' does not exist in your inventory."
            )

        return product

    def _get_transaction(
        self,
        transaction_id: int,
        lock: bool = False
    ) -> Transactions | None:

        query = self.db.query(Transactions).filter(
            Transactions.id == transaction_id,
            Transactions.user_id == self.user_id
        )

        if lock:
            query = query.with_for_update()

        return query.first()

    def _serialize_transaction(
        self,
        transaction: Transactions
    ) -> dict:

        return {
            "id": transaction.id,
            "transaction_type": transaction.transaction_type.value,
            "total_amount": transaction.total_amount,
            "description": transaction.description,
            "transaction_date": transaction.transaction_date,
            "created_at": transaction.created_at,
            "updated_at": transaction.updated_at,
            "items": [
                {
                    "id": item.id,
                    "product_id": item.product_id,
                    "product_name": item.product_name,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "subtotal": item.subtotal
                }
                for item in transaction.items
            ]
        }

    def _resolve_price(
        self,
        product: Products,
        transaction_type: TransactionType,
        unit_price: Decimal | None
    ) -> Decimal:

        if unit_price is not None:
            return Decimal(str(unit_price))

        price = (
            product.selling_price
            if transaction_type == TransactionType.SALE
            else product.cost_price
        )

        if price is None:
            raise ValueError(
                f"No price has been set for "
                f"'{product.name.title()}'. "
                "Please provide a unit price."
            )

        return Decimal(str(price))

    def _prepare_items(
        self,
        items: list,
        transaction_type: TransactionType
    ) -> list[TransactionItems]:

        transaction_items = []

        for item in items:

            product = self._get_product(item.product_name)

            unit_price = self._resolve_price(
                product,
                transaction_type,
                item.unit_price
            )

            transaction_items.append(
                TransactionItems(
                    product_id=product.id,
                    product_name=product.name,
                    quantity=item.quantity,
                    unit_price=unit_price,
                    subtotal=unit_price * item.quantity
                )
            )

        return transaction_items

    def _calculate_total(self, items: list) -> Decimal:

        return sum(
            (item.subtotal for item in items),
            Decimal("0.00")
        )

    def _get_stock_changes(
        self,
        items: list,
        transaction_type: TransactionType,
        reverse: bool = False
    ) -> dict[int, int]:

        changes = defaultdict(int)

        multiplier = (
            -1 if transaction_type == TransactionType.SALE
            else 1
        )

        if reverse:
            multiplier *= -1

        for item in items:

            if item.product_id is None:
                raise ValueError(
                    f"'{item.product_name.title()}' no longer "
                    "exists in your inventory."
                )

            changes[item.product_id] += (
                item.quantity * multiplier
            )

        return dict(changes)

    def _apply_stock_changes(self, changes: dict[int, int]):

        for product_id, delta in sorted(changes.items()):

            if delta == 0:
                continue

            query = self.db.query(Products).filter(
                Products.id == product_id,
                Products.user_id == self.user_id
            )

            updated = query.filter(
                Products.quantity + delta >= 0
            ).update(
                {
                    Products.quantity:
                        Products.quantity + delta
                },
                synchronize_session=False
            )

            if not updated:

                product = query.first()

                if not product:
                    raise ValueError(
                        "A product associated with this "
                        "transaction no longer exists."
                    )

                raise ValueError(
                    f"There isn't enough stock for "
                    f"'{product.name.title()}'."
                )

    # -----------------------------------------------------
    # Create
    # -----------------------------------------------------

    def create_transaction(self, data: dict):

        try:

            transaction_data = TransactionCreate(**data)

            items = self._prepare_items(
                transaction_data.items,
                transaction_data.transaction_type
            )

            total_amount = self._calculate_total(items)

            stock_changes = self._get_stock_changes(
                items,
                transaction_data.transaction_type
            )

            self._apply_stock_changes(stock_changes)

            transaction = Transactions(
                user_id=self.user_id,
                transaction_type=transaction_data.transaction_type,
                total_amount=total_amount,
                description=transaction_data.description,
                items=items
            )

            if transaction_data.transaction_date is not None:
                transaction.transaction_date = (
                    transaction_data.transaction_date
                )

            self.db.add(transaction)
            self.db.commit()
            self.db.refresh(transaction)

            return {
                "success": True,
                "message": (
                    f"{transaction.transaction_type.value.title()} "
                    f"#{transaction.id} recorded successfully "
                    f"with {len(items)} item(s). "
                    f"Total: £{total_amount:.2f}."
                ),
                "data": self._serialize_transaction(transaction)
            }

        except (ValidationError, ValueError) as error:

            self.db.rollback()

            return {
                "success": False,
                "message": str(error)
            }

        except IntegrityError:

            self.db.rollback()

            return {
                "success": False,
                "message": "Invalid transaction details."
            }

        except Exception:

            self.db.rollback()

            return {
                "success": False,
                "message": "Failed to record transaction."
            }

    # -----------------------------------------------------
    # Read
    # -----------------------------------------------------

    def read_transaction(self, transaction_id: int):

        transaction = self._get_transaction(transaction_id)

        if not transaction:

            return {
                "success": False,
                "message": (
                    f"I couldn't find transaction "
                    f"#{transaction_id}."
                )
            }

        lines = [
            f"Transaction #{transaction.id}",
            f"Type: {transaction.transaction_type.value.title()}",
            ""
        ]

        for item in transaction.items:

            lines.append(
                f"• {item.product_name.title()}: "
                f"{item.quantity} × £{item.unit_price:.2f} "
                f"= £{item.subtotal:.2f}"
            )

        lines.append(
            f"\nTotal: £{transaction.total_amount:.2f}"
        )

        return {
            "success": True,
            "message": "\n".join(lines),
            "data": self._serialize_transaction(transaction)
        }

    def read_transactions(
        self,
        transaction_type: TransactionType | None = None
    ):

        query = self.db.query(Transactions).filter(
            Transactions.user_id == self.user_id
        )

        if transaction_type is not None:

            query = query.filter(
                Transactions.transaction_type == transaction_type
            )

        transactions = query.order_by(
            Transactions.transaction_date.desc(),
            Transactions.id.desc()
        ).all()

        if not transactions:

            return {
                "success": True,
                "message": "No transactions found.",
                "data": []
            }

        lines = ["Your transactions:"]

        for transaction in transactions:

            lines.append(
                f"• #{transaction.id} | "
                f"{transaction.transaction_type.value.title()} | "
                f"£{transaction.total_amount:.2f} | "
                f"{transaction.transaction_date:%d/%m/%Y}"
            )

        return {
            "success": True,
            "message": "\n".join(lines),
            "data": [
                self._serialize_transaction(transaction)
                for transaction in transactions
            ]
        }

    # -----------------------------------------------------
    # Update
    # -----------------------------------------------------

    def update_transaction(
        self,
        transaction_id: int,
        data: dict
    ):

        try:

            transaction = self._get_transaction(
                transaction_id,
                lock=True
            )

            if not transaction:

                self.db.rollback()

                return {
                    "success": False,
                    "message": (
                        f"I couldn't find transaction "
                        f"#{transaction_id}."
                    )
                }

            update_data = TransactionUpdate(**data)

            changes = update_data.model_dump(
                exclude_unset=True,
                exclude_none=True
            )

            new_type = changes.get(
                "transaction_type",
                transaction.transaction_type
            )

            if (
                "items" in changes
                or new_type != transaction.transaction_type
            ):

                old_stock_changes = self._get_stock_changes(
                    transaction.items,
                    transaction.transaction_type,
                    reverse=True
                )

                new_items = (
                    self._prepare_items(
                        update_data.items,
                        new_type
                    )
                    if "items" in changes
                    else transaction.items
                )

                new_stock_changes = self._get_stock_changes(
                    new_items,
                    new_type
                )

                net_changes = defaultdict(int)

                for product_id, delta in old_stock_changes.items():
                    net_changes[product_id] += delta

                for product_id, delta in new_stock_changes.items():
                    net_changes[product_id] += delta

                self._apply_stock_changes(dict(net_changes))

                if "items" in changes:
                    transaction.items = new_items

                transaction.transaction_type = new_type

                transaction.total_amount = self._calculate_total(
                    transaction.items
                )

            if "description" in changes:
                transaction.description = changes["description"]

            if "transaction_date" in changes:
                transaction.transaction_date = (
                    changes["transaction_date"]
                )

            self.db.commit()
            self.db.refresh(transaction)

            return {
                "success": True,
                "message": (
                    f"Transaction #{transaction_id} "
                    "updated successfully."
                ),
                "data": self._serialize_transaction(transaction)
            }

        except (ValidationError, ValueError) as error:

            self.db.rollback()

            return {
                "success": False,
                "message": str(error)
            }

        except Exception:

            self.db.rollback()

            return {
                "success": False,
                "message": (
                    f"Failed to update transaction "
                    f"#{transaction_id}."
                )
            }

    # -----------------------------------------------------
    # Delete
    # -----------------------------------------------------

    def delete_transaction(self, transaction_id: int):

        try:

            transaction = self._get_transaction(
                transaction_id,
                lock=True
            )

            if not transaction:

                self.db.rollback()

                return {
                    "success": False,
                    "message": (
                        f"I couldn't find transaction "
                        f"#{transaction_id}."
                    )
                }

            stock_changes = self._get_stock_changes(
                transaction.items,
                transaction.transaction_type,
                reverse=True
            )

            self._apply_stock_changes(stock_changes)

            self.db.delete(transaction)
            self.db.commit()

            return {
                "success": True,
                "message": (
                    f"Transaction #{transaction_id} deleted "
                    "and inventory adjusted successfully."
                )
            }

        except ValueError as error:

            self.db.rollback()

            return {
                "success": False,
                "message": str(error)
            }

        except Exception:

            self.db.rollback()

            return {
                "success": False,
                "message": (
                    f"Failed to delete transaction "
                    f"#{transaction_id}."
                )
            }