# Architecture

One deployable with separate modules. Dispatch runs as background tasks, never
inside an HTTP request.

```mermaid
flowchart LR
  C[Clients] --> API[FastAPI]
  P[Payment provider] -->|signed webhook| API
  API --> PG[(Postgres)]
  API -->|pings, queue| R[(Redis)]
  W[Dispatch worker, expiry, reconciler] --> PG
  W --> R
  API -->|SSE| C
  API --> LLM[LLM with tools]
```

## Data model
- `users`, `restaurants`, `riders` (capacity, load)
- `orders` (unique customer + idempotency key), `order_events`
- `offers` (one pending or accepted offer per order)
- `payment_events` (event id as primary key)
- Redis: `riders:geo`, `riders:seen`, `dispatch:queue`

## States
PLACED > ACCEPTED > READY > PICKED_UP > DELIVERED. Accept requires payment.
Cancel: PLACED (customer, restaurant, admin), ACCEPTED (restaurant, admin),
READY (admin).

## No double assignment
- Dispatch, accept and expiry lock the order row first.
- Accept and expiry change an offer only while it is PENDING.
- A rider slot is reserved at offer time with `load < capacity`, backed by a
  CHECK constraint.
- A partial unique index allows one active offer per order.
- A late accept gets 409. A reconciler re-queues READY orders with no offer.

## Scaling location writes
Pings touch only Redis. Riders silent for 60s are filtered out and swept.
Next step: split GEO keys by city or zone.

## Trade-offs and limitations
- Sorted-set queue: lost jobs are recovered by the reconciler, not by acks.
- SSE polls once a second per subscriber; pub/sub would scale further.
- Workers share the API process (free hosting).
- ETA uses straight-line distance x 1.3 at 20 km/h.
- No menu: the order total comes from the client, and items are not stored.
- No refunds on cancellation.
- `?token=` can appear in access logs.
- `/api/eval` is open when `ENABLE_EVAL=true`, for automated tests only.