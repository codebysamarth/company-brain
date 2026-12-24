# Company Brain — Multi-Agent Operating System

A unified full-stack Multi-Agent Operating System combining **RAG Data Ingestion & Search**, **LangGraph Multi-Agent Orchestration**, and **RBAC + Governance & Compliance UI** in a single repository.

## Project Structure

```text
company-brain-main/
├── backend/
│   ├── app/              # Auth/RBAC, Governance Hub APIs & Gateway (Port 8000)
│   ├── alembic/          # Gateway database migrations
│   ├── orchestrator/     # LangGraph Multi-Agent Orchestrator (Port 8002)
│   ├── rag/              # Data Ingestion, Hybrid Search & Celery Workers (Port 8001)
│   ├── tests/            # Gateway backend unit & integration tests
│   ├── requirements.txt  # Gateway Python dependencies
│   └── .env.example      # Gateway environment template
├── frontend/             # React 18 + TypeScript + Vite SPA (Port 5173)
├── contracts/            # Shared OpenAPI & TypeScript schemas
├── docs/                 # Project overview & architecture documentation
├── run_all.ps1           # One-command launcher for all 5 services
└── WORKFLOW_TEST_INPUTS.md
```

---

## 1. Prerequisites (Install Once)

1. **Python 3.11+**
2. **Node.js 18+** & **npm**
3. **PostgreSQL** running on `127.0.0.1:5432`
4. **Redis** running on `127.0.0.1:6379`
5. **Qdrant** running on `127.0.0.1:6333`

---

## 2. One-Time Setup on a New Device

```powershell
# 1. RAG Service (backend/rag)
cd backend\rag
python -m venv .venv
.\.venv\Scripts\pip install -e .
copy .env.example .env   # Configure PostgreSQL, Redis, Qdrant URLs
cd ..\..

# 2. Orchestrator Service (backend/orchestrator)
cd backend\orchestrator
python -m venv .venv
.\.venv\Scripts\pip install -e .
copy .env.example .env   # Set SEARCH_API_URL=http://127.0.0.1:8001/api/v1 and SEARCH_API_MOCK=false
.\.venv\Scripts\alembic upgrade head
cd ..\..

# 3. Gateway Backend (backend/)
python -m venv backend\.venv
.\backend\.venv\Scripts\pip install -r backend\requirements.txt
copy backend\.env.example backend\.env   # Set USE_LIVE_TEAM_B=true, TEAM_B_URL=http://127.0.0.1:8002, SEARCH_API_URL=http://127.0.0.1:8001/api/v1, SEED_DEMO_USERS=true
.\backend\.venv\Scripts\python -m backend.app.db.seed

# 4. Frontend (frontend/)
cd frontend
npm install
copy .env.example .env
cd ..
```

*(Ensure corporate knowledge documents are ingested into `backend/rag` Qdrant before testing live RAG workflows.)*

---

## 3. Run Everything (One Command)

Make sure **PostgreSQL**, **Redis**, and **Qdrant** are running, then run from the project root:

```powershell
.\run_all.ps1
```

This launches all 5 services (`8001`, Celery worker, `8002`, `8000`, `5173`). Open **`http://127.0.0.1:5173`** once startup completes.

---

## 4. Login Credentials & Testing

| Role | Username | Password | Capabilities |
| :--- | :--- | :--- | :--- |
| **Administrator** | `admin` | `AdminPass123!` | All 4 workflows (including `Prompt Regression Test`), Risk deletion, Admin User Management |
| **Operator** | `operator` | `OperatorPass123!` | Trigger standard workflows, add/update Governance entries |
| **Viewer** | `viewer` | `ViewerPass123!` | Read-only access across Dashboard, Workflows, Activity Stream, and Governance Hub |

See **[WORKFLOW_TEST_INPUTS.md](./WORKFLOW_TEST_INPUTS.md)** for ready-to-paste queries and expected outputs for every workflow and Governance Hub module.
