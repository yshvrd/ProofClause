---
inclusion: always
---
<!------------------------------------------------------------------------------------
   Add rules to this file or a short description and have Kiro refine them for you.
   
   Learn about inclusion modes: https://kiro.dev/docs/steering/#inclusion-modes
-------------------------------------------------------------------------------------> 
# ProofClause Architecture & Scope Guardrails

- **Stack:** Python 3.11+, FastAPI, Pydantic v2, `z3-solver`, `pytest`, `hypothesis` in `backend/`; Vite + React + TypeScript (dark-mode blueprint aesthetic) in `frontend/`; local Python MCP server in `mcp_server/`.
- **Minimal Scope:** Build strictly the 6 contract clause types (`R1`–`R6`) and 3 one-click presets. Do not add authentication, databases, billing, PDF OCR pipelines, or extra clause categories.
- **Zero-Login & Offline Preset Guarantee:** All 3 preset contracts must work deterministically via cached extracted JSON so the app never breaks if external LLM APIs rate-limit.
- **Latency Target:** Interactive slider re-evaluation (`POST /api/simulate`) must run pure Z3 in under 50ms with zero LLM calls.
