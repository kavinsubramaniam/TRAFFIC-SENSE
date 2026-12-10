# Study guide (2 days)

A reading order for learning the whole project, the decisions behind it, and questions you're likely to be asked.

## Day 1: the backend

| # | Read | Why |
|---|---|---|
| 1 | `README.md`, `docs/architecture.md` | The big picture: components and the five request flows |
| 2 | `docker-compose.yaml`, `.env.example`, `docs/infrastructure.md` | What runs where, the network boundary, and every setting |
| 3 | `services/user_service/`: `app.py` → `routes.py` → `services.py` → `dao.py` → `models.py` | One complete service. Every other service has the same shape |
| 4 | `services/user_service/utils/jwt_auth.py` (`create_access_token`) | How the JWT is built: claims, expiry, issuer, audience |
| 5 | `services/api_gateway/app.py`, `utils/handle_gateway_request.py`, `utils/validate_user.py`, `utils/forward_request.py` | Authentication, public routes, header stripping, forwarding |
| 6 | `services/user_service/auth.py` | `require_roles`: the authorization pattern used on every route |
| 7 | `services/user_service/routes.py` (vehicle routes) | A role rule with an ownership check (citizen sees only their own) |
| 8 | `services/challan_service/`: `schemas.py`, `services.py`, `consumer.py` | Human-in-the-loop review (plate required to confirm, checked against the user service's vehicle register), fines, one challan per violation, Kafka consumer |
| 9 | Each service's `tests/` | How every layer is tested without a database: dependency overrides and fakes |

Run `make test` and read any failing output; run `make up && make seed` and try the role matrix with curl.

## Day 2: inference and ML

| # | Read | Why |
|---|---|---|
| 1 | `services/inference_service/auth.py`, `app.py` | Cookie verification without the gateway, CORS with credentials |
| 2 | `services/inference_service/routes.py`, `services/inference_service.py` | Direct upload, streaming to disk, background jobs, the violation → evidence → Kafka step |
| 3 | `services/evidence_storage.py` | MinIO, and why evidence is restricted to `violations/` |
| 4 | `services/pipeline_runner.py` | Why the pipeline runs as a subprocess |
| 5 | `pipeline/deepstream/README.md`, `src/run_pipeline.py`, `src/violation_rules.py` | The GPU pipeline: detect → track → classify → rule |
| 6 | `docs/configuration.md` with the DeepStream and Triton configs | What every model setting does |
| 7 | `ml/README.md`, `ml/traffic_sense_ml/` | Ingestion, training, ONNX export with shape checks, deploy |
| 8 | `frontend/src/lib/api.ts`, `state/AuthContext.tsx`, `components/ProtectedRoute.tsx` | Cookies from the browser side, the direct upload URL, role-based pages |

## Key design decisions

For every library and tool (why it was chosen, alternatives and trade-offs), see [technology-stack.md](technology-stack.md).

| Decision | Why | Trade-off |
|---|---|---|
| JWT in an HTTP-only cookie | JavaScript can't read it, so XSS can't steal it | Needs CORS with credentials, and SameSite for CSRF protection |
| Gateway authenticates, services authorize | One place verifies tokens; each route declares its own roles next to its code | Services must not be reachable except through the gateway, which the private network enforces |
| Private Docker network; only the gateway and inference published | Services that trust `X-User-*` headers can't be reached directly; infrastructure on `127.0.0.1` for dev tools only | Host tools can't call private services; use `docker compose exec` |
| Internal calls go direct, not through the gateway | No extra hop, no service credentials at the gateway; the gateway is for outside traffic | Inside the network, `X-User-Role: service` is trusted without a signature |
| Kafka with two listeners | Containers reach `kafka:29092`, host tools `localhost:9092`; clients reconnect to the advertised address | Two addresses to understand |
| Human-in-the-loop number plate | No ANPR yet; a person reads the plate from the evidence and it must be a registered vehicle, so nobody is fined by a wrong guess | Manual step per violation; ANPR could pre-fill it later |
| Only IDs in the JWT | No personal data (licence, email) in a token the browser holds | A lookup is needed when a service wants details |
| Direct upload to the inference service | Large uploads don't hold gateway memory or connections | The inference service must verify the cookie and set CORS itself |
| Stream uploads to disk in 1 MB chunks | Memory stays flat whatever the file size; 413 above the limit | |
| Background job + polling | Upload returns 202 at once; processing takes minutes | A process restart loses running jobs (a real queue would fix that) |
| DeepStream as a subprocess | A GPU/GStreamer crash fails one job, not the API | Process start-up cost per job |
| Kafka between inference and challan | Decoupled; no lost violations if the challan service is down | One more component to run |
| Database per service | Services deploy and change independently | No cross-database joins; data is fetched over HTTP |
| `auth.py` copied into each service | Each service builds and deploys on its own | Small duplication |
| Evidence behind an authenticated route | Evidence images are personal data | Images pass through the API instead of straight from MinIO |
| Unique `violation_id` on challans + an existence check | Confirming twice never fines twice | |
| Violation rule over many frames | One misclassified frame never fines anyone | A rider seen for under ~15 frames is not reported |
| At-least-once Kafka consumer + idempotent insert | No lost violations when the database is down; redeliveries are skipped by unique `evidence_url` | A unique constraint to maintain |
| Evidence from the best frame of the original video | The plate must be readable: biggest box x confidence picks the closest view, Laplacian variance rejects blur, and the 4K source has 4x the pixels of the 1080p annotated output | One extra decode pass over the video per job; violations are only known at the end of the video |

## Likely interview questions

**How does authentication work end to end?**
The user service checks credentials (bcrypt for staff) and signs a JWT with `user_id`, `role`, `exp`, `iss` and `aud`. It sets the JWT as an HTTP-only, SameSite=Lax cookie. On every request the gateway verifies the signature and claims, removes any `X-User-*` headers the client sent, and forwards the verified identity as headers. Each service then checks the role with `require_roles`.

**Why are users and vehicles one service?**
Services are split by bounded context, not by table. Citizens and their vehicles are one context: a vehicle always belongs to a citizen, and both are simple reference data with no workflow of their own. As separate services, the owner couldn't be a foreign key (separate databases), the vehicle seed had to read the user database, and every lookup paid a network hop. Merged, `vehicles.owner_citizen_id` is a real foreign key. Challans (review workflow, Kafka consumer) and inference (GPU, direct uploads) stay separate because they have their own workflows, failure modes and scaling needs.

**Why can't a client fake `X-User-Role: admin`?**
Two layers:
1. The gateway deletes every incoming `X-User-*` header before adding its own.
2. The user and challan services publish no ports. They're only reachable on the private Docker network, so the only way to them is through the gateway.

The inference service is public, but it never reads those headers; it verifies the JWT cookie itself.

**How is the network locked down?**
Every container joins one bridge network, `trafficsense_backend`, and finds the others by service name.
- Only `api_gateway` (`8000`) and `inference_service` (`8004`) publish ports.
- Postgres, Kafka and MinIO publish on `127.0.0.1` only, for seeding and the ML pipelines on the host.
- The same code runs in both places: `.env` has `localhost` addresses, and the `x-docker-env` anchor in compose overrides them with service names.

**Why do internal calls skip the gateway?**
The gateway is for traffic from outside (north-south). Internal calls (east-west, challan → user service for vehicles) go straight to `http://user_service:8001` with `X-User-Role: service`. That avoids an extra hop and a service credential at the gateway. Hardening would add mTLS between services.

**Why does Kafka need two listeners?**
After the first connection, a Kafka client connects to the address the broker *advertises*. Containers must be told `kafka:29092` and host tools `localhost:9092`, so there's one listener for each.

**How do you attribute a violation to a vehicle without ANPR?**
Human in the loop:
1. The pipeline reports the violation with no plate, and it's stored as pending.
2. The verifier opens the evidence image, reads the plate and confirms with it.
3. The challan service normalizes the plate and checks that it's registered (user service vehicle register, 400 if not). It saves the plate and issues the challan to that vehicle.

A missing plate is 422. With ANPR the plate would be pre-filled, but a person would still confirm before a fine.

**Why doesn't the upload go through the gateway?**
Forwarding means the gateway reads a 300 MB body, which holds memory and a connection for the whole transfer and slows other users. The browser sends it straight to the inference service, which receives the same cookie because cookies are scoped to the host, not the port. The inference service verifies it and checks the role itself.

**What happens when a video is uploaded?**
The file is streamed to a temp file (413 if too large) and a `queued` job is created; the response is 202. In the background the job becomes `running`. DeepStream detects, tracks and classifies, then writes an annotated video and an events file. For each violation the service crops the evidence, uploads it to MinIO and publishes a Kafka event. The job ends `completed` with a summary, or `failed` with the error. The temp file is always deleted.

**How do you avoid fining someone twice?**
The violation rule reports each tracked vehicle once. The challan is created only when the status changes to confirmed and no challan exists for that violation. The database has a unique constraint on `challans.violation_id` as a final guard.

**How do you pick the evidence image?**
The first version cropped the frame where the rule triggered, from the annotated 1080p output. The bike was still far away, and the image was downscaled, re-encoded and had boxes drawn on it (96x268 px; the plate was unreadable). Now:
1. DeepStream keeps each vehicle's top 3 frames by box area x confidence, only from frames the detector actually ran on.
2. It reports violators at the end of the video, so the candidates cover the whole track.
3. The inference service decodes just those frames from the original 4K upload in one sequential pass (frame-accurate for variable-frame-rate video), scales the boxes, and keeps the sharpest crop (Laplacian variance x area).

The result is about 1200x1600 px with a readable plate. Sharpness is checked in Python, not DeepStream, because reading pixels in the probe means mapping GPU buffers.

**What security hardening did you do?**
- Gateway guards: refuse `..`/`//` paths, block cross-site writes by checking `Origin`, and cap request bodies at 1 MB (413).
- Tokens: a known role is required, and `SECRET_KEY` must be at least 32 characters in production (HS256 is only as strong as its secret).
- Staff login runs bcrypt even for unknown emails, so timing doesn't reveal which emails exist.
- Python containers run as a non-root user, and credentials come from `.env`.

**What could go wrong at runtime, and how is it handled?**
- **Two uploads at once:** they would overload the GPU, so a lock runs one pipeline at a time and the rest wait as `queued`.
- **Kafka down:** the publish times out and the job fails instead of hanging.
- **Restart mid-job:** the job is marked failed at startup.
- **Consumer crash, or the database down:** the offset isn't committed, so the message is redelivered, and a duplicate is skipped by the unique `evidence_url`.
- **Two verifiers confirm at once:** the unique `violation_id` means one challan, and the first plate stands.

**How do you test without a database?**
Each route gets its service via `Depends(get_x_service)`. Tests replace that with `app.dependency_overrides` pointing at a service built on a fake DAO. `TestClient(app)` is created without the context manager, so the lifespan (which creates tables) doesn't run. Pure logic (the violation rule, event parsing, evidence path checks) is tested directly.

**Why Triton inside DeepStream instead of a separate Triton server?**
In-process (`nvinferserver` with the C-API) keeps frames on the GPU with no network hop or copy per frame. A separate server makes sense when many clients share the models.

**What are the future plans?**
- ANPR to pre-fill the plate, with the verifier still confirming it.
- OTP and login throttling for citizen login.
- Dedicated GPU job workers behind a job queue.
- Alembic migrations.
- TLS at a reverse proxy, and mTLS between services.
- Refresh tokens.
- Centralised logging and metrics.

**Why build in that order?**
ANPR comes first because it saves the most verifier time on every violation. Login hardening comes next because it protects citizens' data. The infrastructure items (job workers, migrations, TLS, mTLS) matter once the system runs on more than one machine with real traffic, so they follow the features.
