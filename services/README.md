# Services

FastAPI microservices. The frontend talks to the API gateway for everything except video uploads, which go straight to the inference service. In Docker, those two are the only published ports; the other services live on a private network (see `docs/infrastructure.md`).

| Service | Port | What it does | Docs in code |
|---|---|---|---|
| `api_gateway` | 8000 | Verifies the auth cookie and forwards requests with `X-User-Id` and `X-User-Role` | `app.py`, `utils/` |
| `user_service` | 8001 (private) | Citizen and staff login, profile, logout; the vehicle register (vehicles owned by `citizen_id`, plate lookup) | `routes.py` |
| `challan_service` | 8005 (private) | Violation review (verifier enters the plate) and challans; `consumer.py` reads Kafka `violation_events` | `routes.py`, `consumer.py` |
| `inference_service` | 8004 (public) | Direct video upload → DeepStream jobs → evidence + violation events (no plate) | `routes.py`, `services/` |

All configuration comes from the repo-root `.env` (see `.env.example`).

## Every service has the same shape

```
app.py        FastAPI app, lifespan (create tables), /health, runs on 0.0.0.0:<PORT>
routes.py     HTTP endpoints + the roles each one allows
services.py   business logic (DAO and clients injected, so tests pass fakes)
dao.py        database queries
models.py     SQLAlchemy tables
schemas.py    Pydantic request/response models
database.py   engine, Base, create_tables()
auth.py       Identity + require_roles(...)
scripts/      seed_db.py (user_service only)
tests/        pytest, no database needed
Dockerfile    python:3.10-slim, CMD python app.py
```

The gateway has `utils/` instead of the database layers. The inference service has a `services/` package (six collaborators) and `pipeline/` (DeepStream + Triton).

## Running

Each service runs from its own folder:

```bash
cd services/user_service && python app.py
```

The same goes for every service, and `python consumer.py` for the challan consumer. Every service binds to `0.0.0.0` and reloads on code changes when `ENVIRONMENT=local`.

With Docker, everything at once (from the repo root):

```bash
docker compose up -d --build
```

Tests for one service (from its folder):

```bash
../../.venv/bin/python -m pytest -q
```

## Authentication and roles

1. `POST /user_service/login` (citizen, driving licence number) or `/user_service/staff/login` (email and password) sets an HTTP-only `access_token` cookie. The response body has only `{user_id, role}`.
2. The JWT holds `user_id` (the numeric `citizen_id` or `staff_user_id`) and `role` (`citizen`, `admin` or `validator`). It holds no licence number and no email.
3. For every other route the gateway verifies the cookie (signature, `iss`, `aud`, `exp`). It drops any `X-User-*` headers the client sent and adds the verified ones.
4. **Each service authorizes its own routes** with `require_roles(...)` from its `auth.py`: 401 without identity, 403 with the wrong role.
5. **The inference service verifies the cookie itself**, because uploads reach it directly. The cookie is per host, so the browser sends it to `:8004` too.
6. Service-to-service calls (challan → user service, for vehicles) go directly over the private network and send `X-User-Role: service`.
7. **Gateway guards** (`utils/request_guards.py`) run first:
   - `..` and `//` paths get 400.
   - Writes from origins other than the frontend get 403.
   - Bodies over 1 MB get 413.
8. `POST /user_service/logout` clears the cookie. It is public, so an expired session can still log out.

| Route | Allowed roles |
|---|---|
| `POST /user_service/login`, `/staff/login`, `/logout`, every `/health` | public |
| `GET /user_service/profile` | citizen, admin, validator |
| `GET /user_service/vehicles` | admin, validator, service |
| `GET /user_service/vehicles/by_owner/{citizen_id}` | admin, validator, service; citizen only for their own ID |
| `GET /user_service/vehicles/{vehicle_number}` | admin, validator, service |
| `GET /challan_service/violations`, `PUT /violation_status` | admin, validator |
| `GET /challan_service/challans` | admin, validator (all); citizen (own vehicles) |
| `POST /inference_service/process/video` (direct, `:8004`) | admin, validator |
| `GET /inference_service/jobs`, `/jobs/{id}`, `/evidence` | admin, validator |

The gateway rejects `POST /inference_service/process/video` with 400, so uploads can only go direct.

## Reviewing a violation (human in the loop)

The pipeline doesn't read number plates, so violations arrive with `vehicle_number: null`. The verifier opens the evidence, reads the plate and confirms:

```json
PUT /challan_service/violation_status
{"violation_id": 12, "new_status": "confirmed", "vehicle_number": "TN01AB1234"}
```

| Case | Result |
|---|---|
| Confirm without a plate | 422 |
| Plate not registered (user service vehicle register) | 400 |
| Registered plate | 200: the plate is saved, and one challan is issued to that vehicle |
| Confirm again | 200, nothing changes (no second challan) |
| Reject (no plate needed) | 200 |
| Reject after a challan was issued | 409 |
| Unknown violation | 404 |

`violations.evidence_url` is unique, so an event Kafka delivers twice is stored once. On a database created before this change, add the constraint once (no data lost):

```bash
docker exec trafficsense_postgres psql -U trafficsense_user -d challan_service_db -c "ALTER TABLE violations ADD CONSTRAINT violations_evidence_url_key UNIQUE (evidence_url)"
```

The plate is normalized (`tn 01-ab 1234` → `TN01AB1234`). The challan table's `vehicle_number` column is nullable; after pulling this change, drop the challan tables once (see "Resetting the challan tables" below) so they are recreated at startup.

## Seeding test data

The user seed creates citizens, staff and each citizen's vehicles in one transaction. `make seed` runs it.

```bash
cd services/user_service && python -m scripts.seed_db --mode cold
```

- `--mode warm` (the default) seeds only empty tables. `--mode cold` drops and recreates the tables first, which also applies model changes.
- The user seed prints the logins it created:
  - Staff: `admin@trafficsense.in`, `validator1@trafficsense.in`, `validator2@trafficsense.in`. The password is `SEED_STAFF_PASSWORD`, default `password123`.
  - Citizens: their driving licence numbers.
  - A few of the plates it registered (every citizen gets 2 vehicles).

### Resetting the challan tables

Violations arrive only through Kafka, so the challan service has nothing to seed: it creates its tables at startup. To empty them (or apply a model change), drop them and restart the service:

```bash
docker compose exec postgres psql -U trafficsense_user -d challan_service_db -c "DROP TABLE IF EXISTS challans, violations"
```

```bash
docker compose restart challan_service challan_consumer
```

`infra/postgres/init.sql` creates every database on a fresh Postgres volume. If your volume already exists, create a missing database once:

```bash
docker exec -it trafficsense_postgres psql -U trafficsense_user -d postgres -c "CREATE DATABASE challan_service_db"
```

## Future plans

- **ANPR.** An ANPR stage will pre-fill the plate, which the verifier then confirms.
- **Citizen login.** An OTP to the registered phone, plus login throttling.
- **Service-to-service calls.** mTLS or signed service tokens on top of the private network.

The full roadmap is in [docs/architecture.md](../docs/architecture.md#future-plans).
