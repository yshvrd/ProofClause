---
inclusion: fileMatch
fileMatchPattern: "backend/**/*.py"
---
# Z3 Solver & Extraction Safety Invariants

- **Never execute LLM-generated code:** The LLM extractor (`extractor.py`) may ONLY return validated Pydantic JSON matching the 6 typed clause schemas plus verbatim quote spans. It must never emit raw Python or Z3 expressions.
- **Pure Deterministic Solver:** `compiler.py` and `simulator.py` must be 100% deterministic pure functions with zero network calls or randomness.
- **Exact Numeric Witnesses:** Every `UNSAT` verdict must return the conflicting clause IDs (or statute rule ID), a plain-English proof trace, and concrete numeric witness values (e.g., exact day of contradiction or ₹/$ overcharge).
- **Property-Based Testing:** Every requirement `R1`–`R6` must have matching Hypothesis property tests in `tests/test_pbt_compiler.py`.
