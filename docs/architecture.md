# Architecture

## Components

| Component | Port | Tech | Responsibility | Database / store |
|---|---|---|---|---|
| Frontend | 5173 | React, TypeScript, Vite | Staff and citizen dashboards | none |
| API Gateway | 8000 | FastAPI, httpx | Verifies the JWT cookie and forwards requests with the verified identity | none |
| User Service | 8001 | FastAPI, SQLAlchemy, bcrypt | Citizen and staff login, issues the JWT cookie, profile, logout; the vehicle register (vehicles and their owners) | `user_service_db` |
| Challan Service | 8005 | FastAPI, SQLAlchemy | Violation review (verifier enters the plate), challans | `challan_service_db` |
| Challan Consumer | none | confluent-kafka | Stores violation events from Kafka | `challan_service_db` |
| Inference Service | 8004 | FastAPI, DeepStream 9.2, Triton | Video jobs, evidence images, violation events (without a plate) | `inference_db`, MinIO, Kafka |
| Postgres | 5432 | PostgreSQL 16 | One database per service | |
| Kafka | 9092 | Kafka (KRaft, single node) | `violation_events` topic | |
| MinIO | 9000 / 9001 | S3-compatible storage | Evidence images, raw videos, frames, datasets | bucket `traffic-data` |

## Network boundary

| Zone | Components | Reachable from |
|---|---|---|
| **Public** | API Gateway `:8000`, Inference Service `:8004` | Anyone who can reach the machine |
| **Private** | User and Challan services, Challan Consumer | Only other containers on the `trafficsense_backend` Docker network |
| **Localhost only** | Postgres `5432`, Kafka `9092`, MinIO `9000`/`9001` | Only the host machine (`127.0.0.1`), for seeding, the ML pipelines and consoles |

- **Why:** the private services trust the gateway's `X-User-Id`/`X-User-Role` headers. That's only safe if nothing but the gateway can reach them, so they publish no ports at all.
- **Inference is the one exception.** Browsers upload videos to it directly (flow 3). It verifies the JWT cookie and the role itself, and doesn't rely on gateway headers.
- **Internal calls go direct** on the private network by service name, e.g. challan → `http://user_service:8001`, with `X-User-Role: service`. The gateway handles outside (north-south) traffic; service-to-service (east-west) traffic stays inside the network.

**Database per service.** No service reads another service's tables. Cross-service data is fetched over HTTP (challan → user service for vehicles) or sent as events (inference → Kafka → challan).

**Services follow bounded contexts, not tables.** Citizens, staff and vehicles are one context (who people are and what they own), so they live in one service and one database, and `vehicles.owner_citizen_id` is a real foreign key to `citizens`. An earlier version had a separate vehicle service. That forced a plain integer instead of a foreign key and a seed script that read another service's database, with no independent workflow to justify it. Challans (review workflow, Kafka) and inference (GPU, uploads) stay separate because they are.

## Request flows

### 1. Login

```
Browser ──POST /user_service/login──► Gateway (public route) ──► User Service
                                                                    │ look up citizen / verify bcrypt hash
                                                                    │ sign JWT {user_id, role, exp, iss, aud}
Browser ◄── Set-Cookie: access_token=<JWT>; HttpOnly; SameSite=Lax ─┘   body: {user_id, role}
```

- The token lives only in an **HTTP-only cookie**, so JavaScript can't read it (protection against XSS token theft).
- The JWT holds internal IDs only (`user_id`, `role`), never a licence number or email.
- On page load the frontend calls `GET /user_service/profile` to restore the session.

### 2. A normal API request

```
Browser ──GET /challan_service/challans (cookie)──► Gateway
    Gateway: verify signature, exp, iss, aud     (401 if invalid)
             drop any X-User-* headers the client sent
             add X-User-Id: 3, X-User-Role: citizen
    ──► Challan Service: require_roles(admin, validator, citizen)   (403 if not allowed)
        citizen → ask User Service for their vehicles → their challans only
```

### 3. Video upload (direct, not through the gateway)

```
Browser ──POST :8004/inference_service/process/video (cookie, multipart)──► Inference Service
    verify the JWT cookie itself, require admin or validator
    stream the file to disk in 1 MB chunks (413 above MAX_UPLOAD_MB)
    create job (queued) ──► 202 {job_id, status: queued}   (returns immediately)
    background:
        DeepStream subprocess: detect → track → classify helmet → annotated MP4 + events
        for each violation: evidence = sharpest candidate frame cut from the ORIGINAL video → MinIO,
                            publish event → Kafka
        job → completed (summary) or failed (error message)
```

- **Why direct:** a 300 MB video forwarded by the gateway ties up its memory and connections, which slows every other user's requests. The browser cookie is scoped to the host (`localhost`), not the port, so the inference service receives the same cookie the gateway does.
- **The gateway enforces the rule.** It rejects `POST /inference_service/process/video` with 400.
- The frontend polls `GET /inference_service/jobs` through the gateway.

### 4. Violation → verifier enters the plate → challan (human in the loop)

```
Inference ──ViolationEvent (no vehicle_number)──► Kafka violation_events ──► Challan Consumer
                                                   stores violation: status pending, vehicle_number NULL
Verifier opens the evidence image, reads the plate
Verifier ──PUT /challan_service/violation_status {violation_id, confirmed, vehicle_number}──► Challan Service
    422 if confirming without a plate (normalized: "tn 01-ab 1234" → TN01AB1234)
    ──► User Service GET /vehicles/{number}   (400 "not registered" if unknown)
    save plate + status confirmed → issue challan to that plate (fine by type, once)
Citizen ──GET /challan_service/challans──► sees the challan if they own that vehicle
```

- **Why human in the loop:** the pipeline has no number-plate recognition (ANPR/OCR). A wrong automatic guess would fine the wrong person, so a person reads the plate and the system checks it's a registered vehicle before any fine is issued.
- **Decision rules:**
  - Rejecting needs no plate.
  - Once a challan exists, confirming again changes nothing, and rejecting returns 409 (the fine stands).
- **Why Kafka:** the inference service doesn't wait for, or depend on, the challan service. If the challan service is down, events stay in the topic and are stored when the consumer restarts.
- **Fines:** `FINE_AMOUNTS` in `challan_service/services.py` (no_helmet = ₹1000, others ₹500). The unique `challans.violation_id` column means a violation can't be fined twice.

### 5. Evidence images

```
Staff clicks "View" ──GET :8000/inference_service/evidence?evidence_url=...──► Gateway (cookie verified)
    ──► Inference Service: require admin/validator, accept only objects under violations/ ──► MinIO
```

The browser opens the link in a new tab. That's a same-site top-level navigation, so the cookie is sent. Objects outside `violations/`, or paths containing `..`, return 404, so the route can't be used to read other files in the bucket.

## Authentication and roles

**Roles:** `citizen`, `admin`, `validator` (people), and `service` for internal calls between backend services.

| Route | Allowed roles |
|---|---|
| `POST /user_service/login`, `/staff/login`, `/logout`, every `/health` | public |
| `GET /user_service/profile` | citizen, admin, validator |
| `GET /user_service/vehicles` | admin, validator, service |
| `GET /user_service/vehicles/by_owner/{citizen_id}` | admin, validator, service; citizen only for their own ID |
| `GET /user_service/vehicles/{vehicle_number}` | admin, validator, service (plate check on confirm) |
| `GET /challan_service/violations` | admin, validator |
| `PUT /challan_service/violation_status` | admin, validator (confirming needs `vehicle_number`) |
| `GET /challan_service/challans` | admin, validator (all); citizen (own vehicles) |
| `POST /inference_service/process/video` | admin, validator (direct to :8004) |
| `GET /inference_service/jobs`, `/jobs/{id}`, `/evidence` | admin, validator |

**Where it's enforced:**
- **Gateway** (`api_gateway/utils/validate_user.py`): who you are. It checks signature, expiry, issuer, audience, and that `user_id` and `role` are present.
- **Each service** (`auth.py` → `require_roles(...)` on every route): what you may do. It reads the gateway's `X-User-Id` and `X-User-Role` headers.
- **Inference service:** verifies the cookie itself (its own `auth.py`), because uploads bypass the gateway.
- **Service-to-service calls** send `X-User-Role: service`. Clients can't forge it: the gateway removes every client-supplied `X-User-*` header, and the private services publish no ports, so the gateway is the only way in.

## Security controls

| Threat | Control | Where |
|---|---|---|
| Token theft by XSS | JWT only in an HTTP-only cookie | `user_service/routes.py` `set_auth_cookie` |
| Forged identity headers | Gateway strips client `X-User-*`; private services publish no ports | `forward_request.get_forwarded_headers`, `docker-compose.yaml` |
| Forged tokens | Signature + `exp`/`iss`/`aud` + known role required; `SECRET_KEY` ≥ 32 chars (enforced in production) | `validate_user.py`, `jwt_auth.py`, inference `auth.py` |
| CSRF | SameSite=Lax cookie, plus `Origin` must be a frontend origin on POST/PUT/DELETE | `request_guards.check_origin`, inference `app.py` middleware |
| Staff email enumeration | Same bcrypt work for unknown emails (dummy hash) | `user_service/services.py` |
| Path tricks (`..`, `//`) | Refused with 400 before routing | `request_guards.check_path` |
| Memory exhaustion | Gateway bodies ≤ 1 MB (413); uploads streamed to disk ≤ `MAX_UPLOAD_MB`; evidence frames cropped one at a time | `request_guards`, `inference_service.save_upload`, `pipeline_runner.best_evidence` |
| Reading other bucket objects | Evidence route serves only `violations/`, no `..` | `evidence_storage.resolve_object_name` |
| GPU out of memory | One DeepStream run at a time (`GPU_LOCK`); later jobs stay queued | `inference_service.py` |
| Stuck jobs | Kafka flush timeout; unfinished jobs marked failed at startup; pipeline timeout | `violation_producer.py`, inference `app.py`, `pipeline_runner.py` |
| Lost or duplicated violations | Consumer commits only after storing; unique `evidence_url` skips redeliveries | `challan_service/consumer.py`, `models.py` |
| Double fines under concurrency | Unique `challans.violation_id`; the losing confirm returns the first result | `challan_service/services.py`, `dao.py` |
| Container compromise | Python services run as an unprivileged user; credentials come from `.env` | service `Dockerfile`s, `docker-compose.yaml` |

## Data stores

| Store | Contents |
|---|---|
| `user_service_db` | `citizens` (name, email, driving licence), `staff_users` (email, bcrypt hash, role), `vehicles` (number, owner_citizen_id → citizens) |
| `challan_service_db` | `violations` (type, vehicle_number set by the verifier, source, status, confidence, evidence_url), `challans` (violation_id unique, vehicle_number, fine, issued_at) |
| `inference_db` | `jobs` (status, stride, result JSON, error) |
| MinIO `traffic-data` | `violations/` evidence images · `raw_videos/` source videos · `frames_for_labeling/` · `datasets/` cached Roboflow exports |
| Kafka | `violation_events`: one JSON `ViolationEvent` per violation (no plate) |

## Video pipeline (inside the inference service)

```
video → decode (NVDEC) → nvstreammux 1920x1080 → PGIE two-wheeler detector (Triton)
      → NvDCF tracker (stable IDs) → SGIE helmet model on each vehicle crop (Triton)
      → probe: per-track counts + violation rule → nvdsosd boxes → H.264 MP4
```

- Both models are YOLOv8 ONNX files served by Triton *in-process* (`nvinferserver`). The YOLO output is decoded in C++ (`parser/yolo_parser.cpp`).
- **Violation rule** (`violation_rules.py`): tracked for at least 10 frames, labelled `no_helmet` on at least 15, and `no_helmet` more often than `helmet`. Each vehicle is reported once, at the end of the video.
- **Evidence selection:** each vehicle keeps its 3 best frames (largest box x confidence). The inference service cuts them from the *original* upload at full resolution, with no boxes drawn, and keeps the sharpest. The verifier needs a readable plate, and the annotated output is downscaled to 1080p, re-encoded and drawn over.

See [the pipeline README](../services/inference_service/pipeline/deepstream/README.md).

## ML lifecycle

```
MinIO videos → ingestion pipeline → frames → Roboflow (labelling, dataset versions)
             → training pipeline → YOLO fine-tune (MLflow) → ONNX export (shape checked)
             → --deploy → services/inference_service/pipeline/triton/model_repository
```

See [ml/README.md](../ml/README.md).
