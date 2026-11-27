from typing import Literal
from pydantic import BaseModel, Field
class TicketCreate(BaseModel):
    title: str = Field(min_length=4, max_length=200)
    description: str = Field(min_length=10, max_length=4000)


class RunCreate(BaseModel):
    ticket_id: int


class Approval(BaseModel):
    approved: bool
    reviewer: str = Field(min_length=3, max_length=100)


class TicketView(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    tenant_id: str
    title: str
    description: str
    status: str
    priority: str
    resolution_note: str

class WorkflowView(BaseModel):
    id: str
    ticket_id: int
    stage: str
    severity: str
    evidence: list[str]
    recommendation: str
    approval_actor: str