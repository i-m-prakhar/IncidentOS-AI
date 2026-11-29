# IncidentOS AI — LangGraph-Powered Incident Triage & Human-in-the-Loop Automation

> An AI-assisted support and incident workflow service built with **Python, FastAPI, LangGraph, and the OpenAI Responses API**. It analyzes incidents, gathers evidence from approved tools, recommends a next step, and **requires human approval before modifying a support ticket**.

**Stack:** Python 3.14+, FastAPI, Pydantic, LangGraph, OpenAI Responses API, SQLAlchemy, SQLite, pytest, Docker, uv.

## Why I built it

Support teams frequently receive ambiguous incidents with incomplete context. A useful AI assistant should accelerate triage without being allowed to make unreviewed operational changes. IncidentOS splits the workflow into two trust zones:

- **Analysis:** triage the ticket, retrieve relevant evidence, and create a recommendation. LangGraph coordinates these steps; the LLM can generate the proposed ticket note.
- **Action:** a human reviews the proposal. Only the application workflow service—**not the LLM**—may update the ticket, after confirming tenant ownership and a pending approval state.

## Architecture

```mermaid
flowchart TD
    Client[Client / Swagger UI / Demo Script] --> API[FastAPI REST API]
    API --> Security[Demo API Key + Tenant Header Validation]
    Security --> Service[WorkflowService / Domain Layer]

    Service <--> Store[(SQLite via SQLAlchemy<br/>Tickets · Workflow Runs · Audit)]
    Service --> Graph[LangGraph StateGraph]
    Graph <--> Checkpoints[(SQLite Graph Checkpoints)]
    Graph --> Triage[Triage Node<br/>Deterministic Severity Rules]
    Triage --> Investigate[Investigation Node<br/>Synthetic Logs + Runbooks]
    Investigate --> Proposal[Proposal Node]
    Proposal --> LLM[OpenAI Responses API<br/>Evidence-Conditioned Recommendation]
    LLM -. configured tool-calling mode .-> Tools[Allowlisted Read-Only Tools<br/>lookup_runbook · lookup_logs]
    Tools -. evidence .-> LLM
    LLM --> Gate[LangGraph interrupt<br/>Human Approval Required]
    Gate --> Review{Human Reviewer}
    Review -->|Reject| Reject[Record Rejection + Audit<br/>Ticket Unchanged]
    Review -->|Approve| Resume[Command resume + State Validation]
    Resume --> Apply[WorkflowService Applies Ticket Update<br/>and Audit in DB Transaction]
    Reject --> Store
    Apply --> Store
```

**Design note:** The `triage_agent` and `investigation_agent` names refer to **bounded graph nodes**; Triage and evidence selection are deterministic. 

### Workflow state and decision boundary

```mermaid
stateDiagram-v2
    [*] --> created
    created --> awaiting_approval: triage, investigation, LLM proposal
    created --> failed: analysis error
    awaiting_approval --> applied: reviewer approves
    awaiting_approval --> rejected: reviewer rejects
    applied --> [*]
    rejected --> [*]
    failed --> [*]
```

**Invariant:** The ticket is not modified while the workflow is `awaiting_approval`. A rejected proposal is never applied. Repeated decisions are rejected (HTTP `409`) in the sequential workflow path.

## How an incident is processed

1. **Create a ticket:** An authorized demo request posts a ticket with a title and description to `POST /tickets`.
2. **Start the workflow:** `POST /workflows` creates a run ID, checks tenant ownership, and starts the graph.
3. **Triage:** `triage_agent` determines a severity label using explicit rules (`high`, `medium`, `low`).
4. **Investigate:** `investigation_agent` collects relevant **synthetic** runbook guidance and log excerpts.
5. **Recommend:** The proposal node uses the configured **OpenAI Responses API** mode to write an investigation-oriented note from the ticket and evidence. In tool-calling mode, model-requested lookups are limited to read-only allowlisted functions.
6. **Pause for review:** LangGraph's `interrupt(...)` pauses the graph with a persisted checkpoint. The application stores the visible proposal and marks the run `awaiting_approval`.
7. **Approve or reject:** `POST /workflows/{run_id}/decision` validates tenant, run state and graph checkpoint; `Command(resume=...)` resumes the graph. A reviewer-approved update is applied by the domain service, not by the model.
8. **Audit:** The system records creation, proposal, decision, and failure events.

## Technology and architecture decisions

| Component | Choice | Reason |
|---|---|---|
| API layer | FastAPI + Pydantic | Typed request/response contracts and generated OpenAPI documentation |
| Orchestration | LangGraph `StateGraph` | Explicit nodes, state, interrupts, resume semantics, and checkpoints |
| LLM | OpenAI Responses API | Evidence-conditioned recommendations; controlled function calling |
| Evidence tools | Python allowlist | Read-only access to synthetic runbook/log data, not arbitrary execution |
| Relational data | SQLAlchemy + SQLite | Ticket, workflow and audit persistence with straightforward local setup |
| Graph checkpointing | LangGraph SQLite checkpointer | Local persistence of interrupted workflow state |
| Security boundary | WorkflowService + reviewer decision | Prevents LLM output from directly becoming a ticket write |
| Reproducibility | uv + pytest + Docker | Dependency management, automated validation and repeatable local runs |

## Run locally with uv

Start the server:

```bash
uv run uvicorn app.main:app --reload
```

- Health endpoint: http://127.0.0.1:8000/health
- Interactive API docs: http://127.0.0.1:8000/docs

**Fallback demo:** You can independently test the deterministic workflow with `WORKFLOW_ENGINE=local` and `LLM_PROVIDER=rules` (no OpenAI key required).

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Health check and active workflow engine |
| `POST` | `/tickets` | Create a support ticket |
| `GET` | `/tickets/{ticket_id}` | Get a tenant-scoped ticket |
| `POST` | `/workflows` | Run triage/investigation/proposal and pause for approval |
| `GET` | `/workflows/{run_id}` | View evidence, recommendation and stage |
| `POST` | `/workflows/{run_id}/decision` | Approve or reject a proposed ticket update |
| `GET` | `/workflows/{run_id}/audit` | Read audit history |

For demo calls, include:

```http
X-API-Key: local-dev-key
X-Tenant-ID: prakhar
```

## Tests and validation

```bash
uv run pytest -q
```
**Verification note:** The design and initial reference files support these integrations. Their live behavior and measured outcomes should be reported using results from *your current codebase*; the original offline test results alone are not evidence of successful end-to-end LangGraph/OpenAI execution.

## Security, evaluation and production roadmap

**Safety controls implemented:** restricted tool names/arguments, read-only evidence tools, bounded tool loops, tenant-scoped data queries, audit events, and a human approval gate for any ticket update.
