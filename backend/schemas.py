from typing import Literal
from pydantic import BaseModel, Field


class ExtractedLineItem(BaseModel):
    date: str = Field(default="2026-12-01", description="Billing date YYYY-MM-DD")
    description: str = Field(..., description="Exact item or service name from bill")
    category: Literal[
        "room", "surgeon", "doctor", "ot", "procedure",
        "diagnostics", "pharmacy", "consumables", "admin", "other"
    ] = "other"
    quantity: float = 1.0
    unit_price: float = 0.0
    total_price: float = 0.0


class ExtractedBillSchema(BaseModel):
    hospital_name: str = "Unknown Hospital"
    billed_total: float = 0.0
    line_items: list[ExtractedLineItem] = Field(default_factory=list)


class JargonItem(BaseModel):
    term: str
    plain_english: str


class FlagExplanation(BaseModel):
    description: str
    cited_clause: str = ""
    action_tip: str


class AuditEnrichmentSchema(BaseModel):
    executive_summary: str
    medical_jargon: list[JargonItem] = Field(default_factory=list)
    flag_explanations: list[FlagExplanation] = Field(default_factory=list)
    dispute_email: str


class StatusUpdateRequest(BaseModel):
    status: Literal["Draft", "Disputed", "Resolved"]

