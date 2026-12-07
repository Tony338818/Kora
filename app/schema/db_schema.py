import enum

from sqlalchemy import CheckConstraint, Enum, Numeric, UniqueConstraint, create_engine, Column, String, Integer, Boolean, ForeignKey, Float, DateTime, func
from sqlalchemy.orm import sessionmaker, declarative_base, relationship
from dotenv import load_dotenv
import os
from datetime import datetime

load_dotenv()
DATABASE_URL = os.getenv('DATABASE_URL')
engine = create_engine(DATABASE_URL)
Session = sessionmaker(bind=engine)
Base = declarative_base()


# 1. Users Table
class Users(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(30), nullable=True)
    phone_number = Column(String(20), unique=True, nullable=False)
    email = Column(String(50), unique=True, nullable=True)
    business_name = Column(String(50), nullable=True)
    business_address = Column(String(50), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    products = relationship("Products", back_populates="user", cascade="all, delete-orphan")
    transactions = relationship("Transactions", back_populates="user", cascade="all, delete-orphan")


# 2. Products Table
class Products(Base):
    __tablename__ = "products"

    id = Column(Integer,primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100),nullable=False)

    quantity = Column(Integer, nullable=False, default=0)

    cost_price = Column(Float)
    selling_price = Column(Float)

    description = Column(String(255))
    img_url = Column(String(255))

    user = relationship( "Users", back_populates="products" )
    transaction_items = relationship(
    "TransactionItems",
    back_populates="product"
)

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "name",
            name="uq_user_product_name"
        ),
    )


class TransactionType(str, enum.Enum):
    SALE = "sale"
    PURCHASE = "purchase"


class Transactions(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer, ForeignKey("users.id"),
        nullable=False, index=True
    )

    transaction_type = Column(
        Enum(TransactionType), nullable=False
    )

    total_amount = Column(Numeric(14, 2), nullable=False)
    description = Column(String, nullable=True)

    transaction_date = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )
    
    user = relationship(
    "Users",
    back_populates="transactions"
)

    items = relationship(
        "TransactionItems",
        back_populates="transaction",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("total_amount >= 0"),
    )


class TransactionItems(Base):
    __tablename__ = "transaction_items"

    id = Column(Integer, primary_key=True)

    transaction_id = Column(
        Integer,
        ForeignKey("transactions.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    product_id = Column(
        Integer,
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True
    )

    product_name = Column(String, nullable=False)

    quantity = Column(Integer, nullable=False)
    unit_price = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(14, 2), nullable=False)

    transaction = relationship(
        "Transactions",
        back_populates="items"
    )
    
    product = relationship(
    "Products",
    back_populates="transaction_items"
)

    __table_args__ = (
        CheckConstraint("quantity > 0"),
        CheckConstraint("unit_price >= 0"),
        CheckConstraint("subtotal >= 0"),
    )
Base.metadata.create_all(engine)