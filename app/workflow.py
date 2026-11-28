import json
import sqlite3
from uuid import uuid4
from sqlalchemy import select
from .storage import Ticket, Workflow, Audit, add_audit
from .schemas import WorkflowView
from .logic import triage_rules, investigate, optional_llm_plan
from .settings import get_settings

class Conflict(Exception):
    pass
class NotFound(Exception):
    pass


class WorkflowService:
    def __init__(self, session_factory, engine="local", checkpoint_path="data/checkpoints.sqlite3"):
        self.sessions = session_factory
        self.engine = engine
        self.graph = None
        self.conn = None
        if engine == "langgraph":
            from pathlib import Path
            from langgraph.graph import StateGraph, START, END
            from langgraph.types import interrupt
            from langgraph.checkpoint.sqlite import SqliteSaver
            from typing import TypedDict
            Path(checkpoint_path).parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(checkpoint_path, check_same_thread=False)
            saver = SqliteSaver(self.conn)

            class GraphState(TypedDict, total=False):
                title: str
                description: str
                severity: str
                evidence: list[str]
                recommendation: str
                approved: bool
                
            def triage(state):
                _, sev = triage_rules(state["title"], state["description"])
                return {"severity": sev}
                
            def research(state):
                return {"evidence": investigate(state["title"], state["description"])}
                
            def propose(state):
                return {"recommendation": optional_llm_plan(state["title"], state["description"], state["evidence"])}
            
            def gate(state):
                approved = interrupt({"recommendation": state["recommendation"], "requires": "human_approval"})
                return {"approved": bool(approved)}
                
                builder = StateGraph(GraphState)
                builder.add_node("triage_agent", triage)
                builder.add_node("investigation_agent", research)
                builder.add_node("proposal", propose)
                builder.add_node("human_approval", gate)
                builder.add_edge(START, "triage_agent")
                builder.add_edge("triage_agent", "investigation_agent")
                builder.add_edge("investigation_agent", "proposal")
                builder.add_edge("proposal", "human_approval")
                builder.add_edge("human_approval", END)
                self.graph = builder.compile(checkpointer=saver)



    def create_run(self, tenant: str, ticket_id: int):
        with self.sessions() as db:
            ticket = db.scalar(select(ticket).where(Ticket.id == ticket_id,
                                                    Ticket.tenant_id == tenant))

            if not ticket:
                raise NotFound("Ticket not found in this tennant")

            run_id = str(uuid4())
            run = Workflow(id=run_id, tenant_id=tenant, ticket_id=ticket_id)
            db.add(run)
            add_audit(db, tenant, run_id, "created", "User started analysis")
            db.commit()
            title, description = ticket.title, ticket.description
            try:
                if self.graph:
                    result = self.graph.invoke({"title": title, "description": description},
                                            config={"configurable": {"thread_id": run_id}})
                    # LangGraph interrupts before any write. Persist visible proposal separately.
                    snapshot = self.graph.get_state({"configurable": {"thread_id": run_id}})
                    values = snapshot.values
                    severity = values["severity"]
                    evidence = values["evidence"]
                    proposal = values["recommendation"]
                    if not snapshot.next:
                        raise RuntimeError("Expected an approval interrupt")
                else:
                    _, severity = triage_rules(title, description)
                    evidence = investigate(title, description)
                    proposal = optional_llm_plan(title, description, evidence)
                with self.sessions() as db:
                    run = db.scalar(select(Workflow).where(Workflow.id == run_id, Workflow.tenant_id == tenant))
                    run.severity = severity
                    run.evidence = json.dumps(evidence)
                    run.recommendation = proposal
                    run.stage = "awaiting_approval"
                    add_audit(db, tenant, run_id, "proposal_created", "Awaiting reviewer decision")
                    db.commit()
            except Exception as exc:
                with self.sessions() as db:
                    run = db.scalar(select(Workflow).where(Workflow.id == run_id, Workflow.tenant_id == tenant))
                    run.stage = "failed"
                    add_audit(db, tenant, run_id, "failed", type(exc).__name__)
                    db.commit()
                raise
            return self.get_run(tenant, run_id)

    def get_run(self, tenant, run_id):
        with self.sessions() as db:
            run = db.scalar(select(Workflow).where(Workflow.id == run_id, Workflow.tenant_id == tenant))
            if not run:
                raise NotFound("Workflow not found in this tenant")
            return WorkflowView(id=run.id, ticket_id=run.ticket_id, stage=run.stage,
                                severity=run.severity, evidence=json.loads(run.evidence),
                                recommendation=run.recommendation, approval_actor=run.approval_actor)

    def approve(self, tenant, run_id, approved: bool, reviewer: str):
        with self.sessions() as db:
            run = db.scalar(select(Workflow).where(Workflow.id == run_id, Workflow.tenant_id == tenant))
            if not run:
                raise NotFound("Workflow not found in this tenant")
            if run.stage != "awaiting_approval":
                raise Conflict("Only a pending workflow may be decided; duplicate decisions are blocked")
            ticket = db.scalar(select(Ticket).where(Ticket.id == run.ticket_id, Ticket.tenant_id == tenant))
            # In the LangGraph path, the approval interrupt must exist before state mutation.
            if self.graph:
                snapshot = self.graph.get_state({"configurable": {"thread_id": run_id}})
                if not snapshot.next or "human_approval" not in snapshot.next:
                    raise Conflict("Checkpoint is not awaiting an approval")
                from langgraph.types import Command
                self.graph.invoke(Command(resume=approved), config={"configurable": {"thread_id": run_id}})
            if approved:
                ticket.status = "investigating"
                ticket.priority = {"high": "P1", "medium": "P2", "low": "P3"}.get(run.severity, "P3")
                ticket.resolution_note = run.recommendation
                run.stage = "applied"
                add_audit(db, tenant, run_id, "approved_and_applied", f"reviewer={reviewer}")
            else:
                run.stage = "rejected"
                add_audit(db, tenant, run_id, "rejected", f"reviewer={reviewer}")
            run.approval_actor = reviewer
            db.commit()
        return self.get_run(tenant, run_id)