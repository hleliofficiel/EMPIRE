"""Request bodies for the HTTP API."""
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class OwnerLogin(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class CustomerRegister(BaseModel):
    email: EmailStr
    name: str = Field(default="", max_length=200)
    password: str = Field(min_length=8, max_length=200)


class CustomerLogin(BaseModel):
    email: EmailStr
    password: str


class OrderCreate(BaseModel):
    product_id: int
    quantity: int = Field(default=1, ge=1, le=20)


class SupportTicket(BaseModel):
    question: str = Field(min_length=3, max_length=4000)
    order_reference: str | None = None


class ResearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=300)
    run_now: bool = True


class PolicyProposal(BaseModel):
    owner_pct: float = Field(ge=0, le=100)
    reserve_pct: float = Field(ge=0, le=100)
    reinvest_pct: float = Field(ge=0, le=100)
    innovation_pct: float = Field(ge=0, le=100)


class WithdrawalCreate(BaseModel):
    amount_cents: int = Field(gt=0)
    note: str = Field(default="", max_length=500)


class ExpenseCreate(BaseModel):
    category: str = Field(min_length=2, max_length=40)
    amount_cents: int = Field(gt=0)
    description: str = Field(min_length=2, max_length=300)
    project_id: int | None = None


class TaskCreate(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    assigned_to: str
    kind: str = "general"
    description: str = ""
    priority: int = Field(default=5, ge=1, le=9)
    payload: dict = {}


class CheckoutRequest(BaseModel):
    order_id: int
    base_url: str = "http://localhost:3000"


class ResolveRequest(BaseModel):
    approve: bool
    note: str = ""


class PolicyApproval(BaseModel):
    policy_id: int


class PaymentSettlement(BaseModel):
    payment_id: int
