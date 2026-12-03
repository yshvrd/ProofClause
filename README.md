# ProofClause

**Neuro-Symbolic Legal Contract Verification powered by Z3 SMT.**

ProofClause extracts structured obligations from legal contracts (PDF or text) and compiles them into formal mathematical constraints solved by Microsoft's **Z3 Theorem Prover**—producing deterministic `SAT` / `UNSAT` verdicts, minimal counterexamples, and interactive what-if simulations across **India**, **US (California)**, and **Internal Logic** modes.



<img width="1440" height="815" alt="Screenshot 2026-12-03 at 11 08 22 PM" src="https://github.com/user-attachments/assets/bf308539-55e5-49dc-a0b4-8e4476cdc541" />

---

## Why ProofClause? (The Frankenstein Architecture)

Standard LLM contract reviewers hallucinate arithmetic, miss compounding late fees, and cannot *prove* whether a clause violates a statutory cap. ProofClause stitches together two fundamentally different paradigms behind a strict **neuro-symbolic firewall**:

```text
PDF / Contract Text
       │
       ▼
┌──────────────────────────────┐
│  LLM Clause Extractor        │  (Groq / OpenAI-compatible, Pydantic v2 validated)
│  Prose ──▶ Typed R1–R6 JSON  │  No legal verdicts, no math
└──────────────┬───────────────┘
               │ Strict Schema Boundary
               ▼
┌──────────────────────────────┐
│  Z3 Formal Compiler & Solver │  (100% deterministic, zero LLM calls)
│  R1–R6 + Statutory Overlays  │  z3.Solver + z3.Optimize + push/pop SimSession
└──────────────┬───────────────┘
               │
               ▼
  SAT / UNSAT Verdict + Concrete Counterexample + Live Sliders + ASCII Redlines
```

---

## Verified Clause Rules (`R1`–`R6`) & Jurisdictions

| Rule | Domain | What Z3 Proves |
| :--- | :--- | :--- |
| **`R1`** | Security Deposit | Deposit vs. statutory or contractual rent multiplier cap |
| **`R2`** | Late Fee Cap | Exact first breach day (`z3.Optimize.minimize(days_late)`), overcharge, unbounded/punitive escalation |
| **`R3`** | Termination Notice | Mutual notice symmetry (`party_a == party_b`) and minimum notice floor |
| **`R4`** | Auto-Renewal & Mandates | Opt-out window `< billing_cycle`, RBI ₹15,000 AFA & 24h pre-debit notice, FTC cancellation mechanism |
| **`R5`** | Liability Cap vs. Indemnity | Uncapped indemnity contradicting an aggregate cap unless an explicit `carve_out_link` exists |
| **`R6`** | Uptime SLA | Guaranteed monthly uptime budget (`(1 - uptime) × 43,200 min`) vs. excluded scheduled maintenance |

### Supported Modes
* **`INDIA` (INR ₹):** Model Tenancy Act 2021 §11 (2× residential / 6× commercial deposit), Indian Contract Act §74 (unbounded/punitive late fees), RBI E-Mandate Framework (₹15,000 AFA & 24h pre-debit notice).
* **`US_CA` (USD $):** California AB 12 / Cal. Civ. Code §1950.5 (1× residential deposit cap), FTC Negative Option / Auto-Renewal cancellation mechanism.
* **`INTERNAL`:** Pure contract-internal mathematical consistency with zero statutory overlays.

---

## Key Features

* **9 Hardened Instant Presets (3 per mode):** Zero-LLM cached contracts covering multi-trap `UNSAT` scenarios and exact-boundary `SAT` carve-out decoys.
* **Live Z3 What-If Simulation (`<50ms`):** Drag deposit, days-late, or notice-day sliders to watch Z3 flip `UNSAT → SAT` in real time using `push()`/`pop()` incremental solving.
* **Highlighted Document & PDF Viewer:** Inline crimson clause highlights with clickable badges jumping straight to proof cards, plus an `Original PDF` toggle.
* **Pure ASCII Redline Export:** Copy or export `.md` checklists sanitized to clean printable ASCII.
* **MCP Server Integration:** Exposes ProofClause verification tools locally via `mcp_server/server.py` (`.kiro/settings/mcp.json`).

---

## Quick Start

### Option 1: Docker Compose (Recommended)

```bash
cp .env.example .env
# Add your LLM_API_KEY in .env (presets work offline even without a key)
docker compose up -d --build
```

* **Frontend:** `http://localhost:5173` (or configured port in `docker-compose.yml`)
* **Backend API:** `http://localhost:8000` (`/docs` for OpenAPI)

### Option 2: Local Development

**Backend (Python 3.12+):**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn backend.main:app --reload --port 8000
```

**Frontend (Node 18+):**
```bash
cd frontend
npm install
npm run dev
```

---

## Running the Test Suite

ProofClause ships with **101 automated tests** covering unit tests, statutory edge cases, API endpoints, preset determinism, anti-lie grounding checks, and Hypothesis Property-Based Tests (`P1`–`P12`):

```bash
.venv/bin/python -m pytest tests/ -q
```

---

## Project Structure

```text
.
├── .kiro/                 # Kiro steering docs, EARS specs, design, tasks, hooks & MCP config
├── backend/               # FastAPI app, Pydantic R1–R6 models, Z3 compiler, simulator, 9 presets
├── frontend/              # React + TypeScript + Vite UI (4-step flow, sliders, PDF/text view)
├── mcp_server/            # Model Context Protocol server for IDE/agent contract verification
├── tests/                 # 101 pytest + Hypothesis property-based tests
├── docker-compose.yml     # Full-stack containerized deployment
└── LICENSE                # MIT License
```

---

## Screenshots 

<img width="1440" height="815" alt="Screenshot 2026-12-03 at 11 08 35 PM" src="https://github.com/user-attachments/assets/6323f902-c493-4231-8c1e-6a2fbef70638" />



<img width="1440" height="815" alt="Screenshot 2026-12-03 at 11 08 29 PM" src="https://github.com/user-attachments/assets/feb9c428-18e6-4f6e-88ef-fe57bbdf4208" />



<img width="1440" height="815" alt="Screenshot 2026-12-03 at 11 08 35 PM" src="https://github.com/user-attachments/assets/2c43eb2f-cbfd-4196-ac05-e453ed13e31c" />



<img width="1440" height="815" alt="Screenshot 2026-12-03 at 11 09 11 PM" src="https://github.com/user-attachments/assets/ab7951cd-228f-4425-84a7-54a23a75061a" />

---

## License

Licensed under the [MIT License](LICENSE).
