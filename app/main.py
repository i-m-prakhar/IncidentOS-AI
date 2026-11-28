from hmac import compare_digest
from fastapi import FastAPI, Depends, Header, HTTPException
from sqlalchemy import select
from .storage import Ticket, Audit, create_session_factory
from .settings import get_settings
from .schemas import TicketCreate, TicketView, WorkflowView, RunCreate, Approval
from .workflow import WorkflowService, Conflict, NotFound


def create_app(session_factory=None, engine=None, checkpoint_path="data/checkpoints.sqlite3"):
    factory = session_factory or create_session_factory()
    svc = WorkflowService(factory, engine or get_settings().workflow_engine, checkpoint_path)
    app = FastAPI(title="IncidentOS AI", version="0.1.0",
                  description="Human-approved incident triage, with deterministic and LangGraph engines")
    app.state.factory = factory
    app.state.service = svc

    def identify(x_api_key: str = Header(default=""), x_tenant_id: str = Header(default="")):
        # Educational demo only: tenant header is not signed/validated against identity.
        if not compare_digest(x_api_key, get_settings().demo_api_key):
            raise HTTPException(401, "Invalid demo API key")
        if not x_tenant_id or len(x_tenant_id) > 64 or not x_tenant_id.replace("-", "").replace("_", "").isalnum():
            raise HTTPException(400, "Provide a valid X-Tenant-ID")
        return x_tenant_id

    @app.exception_handler(NotFound)
    async def handle_not_found(_, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(Conflict)
    async def handle_conflict(_, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.get("/health")
    def health():
        return {"status": "ok", "workflow_engine": "langgraph" if svc.graph else "local"}

    @app.post("/tickets", response_model=TicketView, status_code=201)
    def create_ticket(payload: TicketCreate, tenant: str = Depends(identify)):
        with factory() as db:
            ticket = Ticket(tenant_id=tenant, title=payload.title, description=payload.description)
            db.add(ticket)
            db.commit()
            db.refresh(ticket)
            return ticket

    @app.get("/tickets/{ticket_id}", response_model=TicketView)
    def read_ticket(ticket_id: int, tenant: str = Depends(identify)):
        with factory() as db:
            ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == tenant))
            if ticket is None:
                raise NotFound("Ticket not found in this tenant")
            return ticket

    @app.post("/workflows", response_model=WorkflowView, status_code=201)
    def start_workflow(payload: RunCreate, tenant: str = Depends(identify)):
        return svc.create_run(tenant, payload.ticket_id)

    @app.get("/workflows/{run_id}", response_model=WorkflowView)
    def read_workflow(run_id: str, tenant: str = Depends(identify)):
        return svc.get_run(tenant, run_id)

    @app.post("/workflows/{run_id}/decision", response_model=WorkflowView)
    def decision(run_id: str, payload: Approval, tenant: str = Depends(identify)):
        return svc.approve(tenant, run_id, payload.approved, payload.reviewer)

    @app.get("/workflows/{run_id}/audit")
    def audit(run_id: str, tenant: str = Depends(identify)):
        svc.get_run(tenant, run_id)
        with factory() as db:
            rows = db.scalars(select(Audit).where(Audit.workflow_id == run_id, Audit.tenant_id == tenant).order_by(Audit.id)).all()
            return [{"action": r.action, "details": r.details, "timestamp": r.timestamp} for r in rows]

    return app


app = create_app()
