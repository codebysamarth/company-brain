# Project Overview: Full-Stack Interface & Governance System (Team 1c)

## 1. Project Title and Team Details

**Project title:** Full-Stack Interface & Governance System for a Multi-Agent Operating System (Project 1c)

**Programme:** "Company Brain" Multi-Agent Operating System, Accion Labs

**Team:** 1c, Full-Stack Interface & Governance (Frontend SPA + Auth/RBAC & Governance Microservice)

**Team Details:**

| Roll No. | PRN      | Name                      | Contact    | Email ID                 | Work Delegation                                                                 |
|----------|----------|---------------------------|------------|--------------------------|---------------------------------------------------------------------------------|
| 10       | 12413296 | Nisarg Manishkumar Parmar | 8956759844 | nisarg.parmar241@vit.edu | Governance Hub UI (Risk Matrix, Vendor Evaluation, Audit Checklists) & testing  |
| 31       | 12410070 | Ojas Sanjay Patil         | 7776030549 | ojas.patil24@vit.edu     | FastAPI Auth/RBAC backend, PostgreSQL schema, Alembic migrations & API adapters |
| 55       | 12413971 | Samarth Kiran Pawar       | 7447444532 | samarth.pawar243@vit.edu | Cross-team integration (Teams 1a/1b/1c), E2E verification & Workflow Monitor UI |
| 56       | 12411975 | Sarthak Sharad Pawar      | 8080554194 | sarthak.pawar24@vit.edu  | Zustand state management, WebSocket client manager, UI components & Vitest      |

The Company Brain system is built by three teams whose services integrate end-to-end:

| Team   | Builds                                                    | Relationship to Team 1c                                                                    |
|--------|-----------------------------------------------------------|--------------------------------------------------------------------------------------------|
| 1A     | Data Ingestion & Unified Search API (RAG over company docs)| Team 1c proxies authenticated search queries and surfaces supporting RAG evidence in UI    |
| 1B     | Multi-Agent Orchestration (LangGraph workflows & WS)      | Team 1c triggers/manages workflows via Team 1b REST API and streams live events via WS     |
| **1C** | **Full-Stack Interface & Governance (this repository)**   | **Provides user-facing React SPA, OAuth2/JWT + RBAC security, and Governance Hub engines** |

---

## 2. Problem Statement

Enterprise multi-agent workflows (such as procurement justification, vendor onboarding, invoice verification, and prompt regression testing) cannot be deployed safely without human visibility, strict access control, and auditable governance. Without a dedicated interface and governance layer, operators cannot monitor what agents are doing in real time, unauthorized users could trigger sensitive workflows, and decisions would lack human-in-the-loop compliance records.

Team 1c's task is to build the user-facing application, security gateway, and Governance & Compliance Hub for Company Brain. Specifically, the system must:

- authenticate users via **OAuth2 Password Grant** with short-lived **JWT access tokens**, **bcrypt** password hashing, and silent **Axios** refresh-token rotation;
- enforce **Role-Based Access Control (RBAC)** across **Administrator**, **Operator**, and **Viewer** roles on both the FastAPI backend (HTTP `403` guards) and React frontend (`PermissionGate`);
- stream real-time workflow and agent reasoning events over an authenticated **WebSocket** connection with exponential backoff reconnection, `last_event_id` replay, and a bounded 500-event ring buffer;
- visualize specialist agent execution (`research`, `analysis`, `document_generation`, `compliance`, etc.), Event Trace JSON, and dynamic **Output Artifacts** (highlighting top Team 1a RAG matches and extracted vendor quotes);
- provide three persistent **Governance & Compliance Hub** modules backed by PostgreSQL:
  1. **5×5 Risk Matrix & Register** (Likelihood 1–5 × Impact 1–5 scoring with Admin-only deletion),
  2. **Multi-Criteria Vendor Evaluation & Rankings** (configurable 100% criteria weights, one-click pre-population from completed workflow/RAG outputs, and side-by-side comparison),
  3. **Sequential Audit Checklists** (chronological Step N-1 dependency enforcement with evidence verification and UTC timestamps);
- normalize Team 1a and Team 1b payloads through an **Anti-Corruption Adapter Layer** (`team_adapters.py`) so all three services operate seamlessly end-to-end.

---

## 3. Technical Stack

**Languages and Runtime**

| Technology | Version | Used for |
|------------|---------|----------|
| TypeScript | `^5.2.2` | Type-safe React frontend, Zustand stores, and API/WS contracts |
| Python | 3.11+ (3.13 locally) | FastAPI Auth, RBAC, Governance, and proxy backend |

**Frontend Frameworks and Libraries (`team-1c/frontend`)**

| Technology | Version | Used for |
|------------|---------|----------|
| React / React DOM | `^18.2.0` | Component-based SPA user interface |
| Vite | `^5.1.6` | Fast dev server and production bundling (`tsc && vite build`) |
| Tailwind CSS | `^3.4.1` | Utility-first styling with dark/light theme tokens |
| React Router DOM | `^6.22.3` | Client-side routing (`/`, `/workflows`, `/governance`, `/activity`, `/admin`) |
| Zustand | `^4.5.2` | Auth, Session (draft persistence), Activity ring buffer, and Theme stores |
| TanStack React Query | `^5.28.4` | Server state fetching, caching, and mutations |
| Axios | `^1.6.8` | HTTP client with 401 silent JWT refresh-token queue interceptor |
| `jwt-decode` | `^4.0.0` | Client-side JWT claims and expiry inspection |
| `lucide-react` | `^0.359.0` | UI iconography |
| `clsx` / `tailwind-merge` | `^2.1.0` / `^2.2.2` | Conditional class composition |

**Backend Frameworks, Security & Data Stores (`team-1c/backend`)**

| Technology | Version | Used for |
|------------|---------|----------|
| FastAPI | `>=0.110.0` | REST APIs (Auth, Admin, Governance, Search/Workflow proxy) & WebSocket bridge |
| Uvicorn (`standard`) | `>=0.28.0` | ASGI server with WebSocket support |
| Pydantic / `pydantic-settings` | `>=2.6.4` / `>=2.2.1` | Request/response validation and environment configuration |
| SQLAlchemy + Alembic | `>=2.0.28` / `>=1.13.0` | ORM models (`User`, `RiskRegister`, `VendorEvaluation`, `AuditChecklist`) & migrations |
| PostgreSQL (`psycopg2-binary`) | `>=2.9.9` | Persistent storage for users, RBAC, risks, vendor scorecards, and audit logs |
| PyJWT (`[crypto]`) | `>=2.8.0` | JWT access token signing and verification (HS256) |
| `passlib[bcrypt]` / `bcrypt` | `>=1.7.4` / `>=4.0.0` | Secure password hashing |
| `httpx` | `>=0.27.0` | Async HTTP client proxying requests to Team 1a and Team 1b |
| `websockets` | `>=12.0` | WebSocket client/server bridging to Team 1b Monitoring API |
| `python-multipart` / `python-dotenv` | `>=0.0.9` / `>=1.0.1` | OAuth2 form parsing and `.env` loading |

**Testing**

| Tool | Version | Used for |
|------|---------|----------|
| Vitest | `^1.4.0` | Frontend unit & component tests (stores, WS manager, governance logic, UI) |
| Pytest / `pytest-asyncio` | `>=8.0.0` / `>=0.23.5` | Backend unit & integration tests (Auth, RBAC, Governance, adapters, WS) |

**Tools and Infrastructure**

| Tool | Used for |
|------|----------|
| Git / GitHub | Version control and cross-team repository management |
| PostgreSQL 19 / Redis / Qdrant | Local database and upstream Team 1a/1b backing stores |
| Swagger UI (`/docs`) | Interactive OpenAPI endpoint testing |

**Models**

No machine-learning or language model runs inside Team 1c. Team 1c implements deterministic governance engines (5×5 Risk Matrix scorer, Weighted Multi-Criteria Vendor Evaluation calculator, and Sequential Audit Checklist state validator) and consumes semantic search results from **Team 1a** (BGE-small hybrid retrieval) and workflow execution telemetry from **Team 1b** (LangGraph orchestration).
