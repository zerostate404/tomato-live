# Tomato Live

Order dispatch and live tracking backend (FastAPI, Postgres, Redis, SSE).

- **Live:** https://tomato-live-api-6m39.onrender.com
- **API docs:** https://tomato-live-api-6m39.onrender.com/docs

## Local setup (Python 3.12, Docker)
```bash
cp .env.example .env        # fill in the values
docker compose up -d
docker compose exec -T db psql -U tomato -d tomato < db/schema.sql
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --workers 4
```

## Test and simulate (server running)
```bash
pytest tests -v                    # dispatch races
python scripts/simulate.py         # 200 orders, 100 moving riders
ORDERS=300 python scripts/simulate.py
bash scripts/smoke.sh              # one order end to end (needs jq)
```

## Test logins
| Role | Email | Password |
|---|---|---|
| admin | venuml.dev@gmail.com | !admin@tomato |
| customer | customer@tomato.dev | TomatoCustomer2026! |
| restaurant | restaurant@tomato.dev | 	TomatoRestaurant2026! |
| rider | rider@tomato.dev | TomatoRider2026! |

## Tracking
`GET /api/orders/{id}/track` (SSE). Send a Bearer header, or `?token=` from a
browser. Events: `status` and `location` (rider position and `eta_seconds`).

## AI support
`POST /api/support/ask` with `{"question": "...", "order_id": "optional"}`.
Tools: `get_order_status`, `get_delay_reason`. Without an LLM key or on failure,
a template answers from the same data. Ops: `GET /api/support/delays` (admin).

## Feature status
- Done: auth and roles, state machine, idempotent orders, rider locations and
  offline detection, queued dispatch with 30s offers, live tracking and ETA,
  signed payment webhook, AI support, race tests, simulator, rate limiting
- Not done: route-based batching, surge-aware assignment, frontend

## Load test (300 orders, 100 simulated riders, live free instance)
300 delivered, 0 double assignments, capacity never above 2, 0 errors,
ready-to-offer p95 2.6s (riders polled every 2s).

## AI usage log
| Tool | Used for | My part |
|---|---|---|
| Claude | Design discussion, most code, tests and simulator, debugging help, docs draft | Setup, integration, running and testing locally and on Render |
| Groq (gpt-oss-20b) | Runtime: phrasing support answers | Configuration |