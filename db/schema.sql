CREATE TYPE user_role AS ENUM ('customer','restaurant','rider','admin');
CREATE TYPE order_status AS ENUM
  ('PLACED','ACCEPTED','READY','PICKED_UP','DELIVERED','CANCELLED');
CREATE TYPE offer_status AS ENUM ('PENDING','ACCEPTED','EXPIRED','CANCELLED');

CREATE TABLE users (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  role          user_role NOT NULL,
  email         TEXT UNIQUE,
  password_hash TEXT
);

CREATE TABLE restaurants (
  user_id UUID PRIMARY KEY REFERENCES users(id),
  lat     DOUBLE PRECISION NOT NULL,
  lng     DOUBLE PRECISION NOT NULL
);

CREATE TABLE riders (
  user_id  UUID PRIMARY KEY REFERENCES users(id),
  capacity INT NOT NULL CHECK (capacity > 0),
  load     INT NOT NULL DEFAULT 0,
  CHECK (load >= 0 AND load <= capacity)
);

CREATE TABLE orders (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  customer_id     UUID NOT NULL REFERENCES users(id),
  restaurant_id   UUID NOT NULL REFERENCES restaurants(user_id),
  rider_id        UUID REFERENCES riders(user_id),
  status          order_status NOT NULL DEFAULT 'PLACED',
  total           NUMERIC(10,2) NOT NULL CHECK (total > 0),
  drop_lat        DOUBLE PRECISION NOT NULL,
  drop_lng        DOUBLE PRECISION NOT NULL,
  idempotency_key TEXT NOT NULL,
  request_hash    TEXT NOT NULL,
  paid_at         TIMESTAMPTZ,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (customer_id, idempotency_key)
);

CREATE TABLE order_events (
  id       BIGSERIAL PRIMARY KEY,
  order_id UUID NOT NULL REFERENCES orders(id),
  status   order_status NOT NULL,
  at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE offers (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id   UUID NOT NULL REFERENCES orders(id),
  rider_id   UUID NOT NULL REFERENCES riders(user_id),
  status     offer_status NOT NULL DEFAULT 'PENDING',
  expires_at TIMESTAMPTZ NOT NULL
);

-- at most one live or accepted offer per order
CREATE UNIQUE INDEX one_active_offer ON offers (order_id)
  WHERE status IN ('PENDING','ACCEPTED');

CREATE TABLE payment_events (
  id          TEXT PRIMARY KEY,
  order_id    UUID NOT NULL REFERENCES orders(id),
  received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);