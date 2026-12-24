"""Multi-Agent Orchestration System (Team 1b) - "Company Brain" Multi-Agent OS.

Package layout (built phase by phase - see Execution_Sequence_MultiAgent_Orchestration.docx):
    core/        Orchestrator + agent registry            (Phase 6)
    agents/      Agent loop engine + stub agents          (Phase 5)
    tools/       Tool registry + Search API client        (Phases 3, 8)
    context/     Redis + PostgreSQL context store         (Phase 4)
    api/         FastAPI execution API + auth             (Phase 9)
    monitoring/  WebSocket monitoring + event store       (Phase 10)
    metrics/     Bottleneck detector + metrics store      (Phase 11)
    workflows/   LangGraph workflow definitions           (Phase 7)
    models/      Typed data models                        (Phase 2)
"""

__version__ = "0.1.0"
