# Relapse: persistent-memory incident response

Relapse remembers incidents, records whether each fix actually held (human-verified), and flags when an incident
**relapses** after a fix was marked successful. Memory is the point: Hindsight provides semantic recall, a SQLite
ledger provides deterministic facts (signatures, outcomes, recurrence counts).

## Phase 1 status
See the checklist at the bottom. Short version: domain rules, fakes, ledger and pipeline are **tested**;
the FastAPI/SQLAlchemy/Pydantic layer is written but **not yet executed**. Run the commands below first.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env
pytest -q                                                   # expect everything green; report failures from test_api / SQL tests
uvicorn app.main:create_app --factory --reload              # http://127.0.0.1:8000/docs
```
Try it:
```bash
curl -s localhost:8000/health
curl -s -X POST localhost:8000/incidents -H 'content-type: application/json' -d '{
 "title":"Checkout failing: DB pool exhausted","service":"payments-api",
 "logs":"ERROR FATAL: remaining connection slots are reserved\nERROR connection pool exhausted after 30s"}'
```
In Phase 1 both Gemini and Hindsight are **fakes**; `/health` and every analysis response say so (`backend: "fake"`).

## Rules the code enforces
- **Memory OFF = experimental mode:** no Hindsight calls, no ledger reads, no writes of any kind; response says `mode: experimental_no_memory`.
- **Relapse:** same signature (`service:canonical_failure_mode`) AND an earlier fix whose latest outcome is `held` with a named human verifier. Similar logs alone never qualify. Linked to the original incident and fix.
- **Verification window (default 14 days, `RELAPSE_VERIFICATION_DAYS`):** relapse before the window ends => the fix is graded FAILED; after => fix stays PROVEN and the durability limit is recorded.
- **Evidence integrity:** every historical claim cites an ID (`INC-`, `FIX-`, `OUT-`, `REL-`, `MEM:`). The validator removes unknown IDs; "proven" needs a human-verified PROVEN ledger item; Hindsight hits are context only.
- **Degraded mode:** Hindsight failures/timeouts are reported (`memory.hindsight: degraded`, warnings); ledger evidence still works; nothing pretends semantic recall succeeded.
- **Insufficient info:** returns questions, no recommendation, nothing persisted.

## Security
Secrets live only in server env / AI Studio Secrets. The browser talks to the AI Studio server-side proxy, which adds `X-API-Key`.
`APP_ENV=prod` refuses to start without `RELAPSE_API_KEY`. All inputs validated by Pydantic (size caps, service-name pattern).

## Hindsight spike (run before Phase 2)
```bash
pip install hindsight-client
export HINDSIGHT_BASE_URL=... HINDSIGHT_API_KEY=...
python scripts/hindsight_spike.py write
python scripts/hindsight_spike.py read      # new process => separate-session persistence
```
Send me `data/spike_report.json`; the real adapter will use only what it confirms.

## Deployment note (decision needed)
Cloud Run container disks are ephemeral, so a SQLite file there is lost on restart/redeploy (Hindsight is unaffected).
See the reply for options; verify against Cloud Run docs.

## Checklist
**Completed and run (36 tests passing):** signatures/fingerprints, fix grading, relapse detection, evidence validator, adapter interfaces, fakes with failure injection, in-memory ledger, pipeline covering all 7 scenarios, contract tests.
**Written, NOT executed:** SQLAlchemy models/ledger, Pydantic schemas, FastAPI routes/auth/app factory, `tests/test_api.py`, SQL ledger contract run, Dockerfile, Hindsight spike.
**Pending:** Hindsight spike results, real Hindsight and Gemini adapters (+ contract tests against them), outcome endpoint and incident detail endpoint, seed data (about 25 incidents), `/insights` (reflect), outbox to re-sync incidents with `hindsight_synced=false`, AI Studio proxy and UI, Cloud Run deploy.
