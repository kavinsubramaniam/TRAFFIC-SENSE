# Infrastructure

Everything runs from one file, [`docker-compose.yaml`](../docker-compose.yaml). Each block in it has an inline comment.

## Network boundary

```
                 internet / LAN
                       │
          ┌────────────┴─────────────┐
          │ :8000 api_gateway        │ :8004 inference_service (direct uploads)
 ┌────────┼──────────────────────────┼──────────── trafficsense_backend (private) ┐
 │        ▼                          ▼                                              │
 │  user_service  challan_service  challan_consumer                                 │
 │        │  (no published ports: reachable by service name only)                  │
 │  postgres:5432   kafka:29092   minio:9000                                        │
 └───────────────────────────────────────────────────────────────────────────────┘
          host only: 127.0.0.1:5432  :9092  :9000/:9001  :5050  (dev tools)
```

## Compose services

| Service | Image | Published port | Depends on | Data |
|---|---|---|---|---|
| `api_gateway` | built from `services/api_gateway` | **8000** (public) | user, challan, inference | |
| `inference_service` | built from `services/inference_service` (DeepStream 9.2 + Triton) | **8004** (public: direct upload) | postgres, kafka, minio | `./data/inference_outputs` → `/app/outputs` |
| `user_service` | built from `services/user_service` | none (private, listens on 8001) | postgres (healthy) | |
| `challan_service` | built from `services/challan_service` | none (private, 8005) | postgres, user_service | |
| `challan_consumer` | same image as `challan_service`, runs `python consumer.py` | none | challan_service, kafka | |
| `postgres` | `postgres:16` | `127.0.0.1:5432` | | `./data/postgres_data`; `./infra/postgres` runs `init.sql` on first start |
| `kafka` | `confluentinc/cp-kafka:7.8.3` (KRaft) | `127.0.0.1:9092` | | `./data/kafka_data` |
| `minio` | MinIO-compatible (`pgsty/silo`) | `127.0.0.1:9000` API, `127.0.0.1:9001` console | | `./data/minio_data` |

- **Health checks.** Postgres has a `pg_isready` health check, and services that need the database wait for `service_healthy`. Every application service exposes `GET /health`. From the host only the gateway's and inference's health checks answer; the others answer inside the network (`docker compose exec api_gateway python -c "import httpx; print(httpx.get('http://user_service:8001/health'))"`).
- **Restart policy.** Everything uses `unless-stopped`. The consumer keeps reconnecting if Kafka starts after it.
- **GPU.** `inference_service` needs `gpus: all` (NVIDIA Container Toolkit) and `shm_size: 1gb`, because GStreamer passes frames through shared memory.

## Networking

All containers join one user-defined bridge network, **`trafficsense_backend`** (the compose `default` network, given a fixed name). On it, Docker's DNS resolves each service name to its container: `postgres`, `kafka`, `minio`, `user_service`, and so on.

**Published ports decide what's reachable from outside:**
- `ports: "8000:8000"`: public, on every interface.
- `ports: "127.0.0.1:5432:5432"`: only from the host machine itself.
- No `ports:` key: reachable only from other containers on the network. This applies to the user and challan services, which trust the gateway's `X-User-*` headers. This is what makes that trust safe.

**Same code, two sets of addresses:**
- `.env` holds `localhost` addresses for running a service with `python app.py`.
- Inside Docker, the `x-docker-env` anchor at the top of `docker-compose.yaml` overrides them. `environment:` takes precedence over `env_file:`.

| Setting | `.env` (host) | Docker override |
|---|---|---|
| `*_SERVICE_DB_URL` | `@localhost:5432/...` | `@postgres:5432/...` |
| `KAFKA_BOOTSTRAP_SERVERS` | `localhost:9092` | `kafka:29092` |
| `MINIO_ENDPOINT` | `localhost:9000` | `minio:9000` |
| `USER/CHALLAN/INFERENCE_SERVICE_HOST` | `localhost` | the service name |

The gateway builds each downstream URL from `<SERVICE>_HOST` and `<SERVICE>_PORT` (`utils/forward_request.get_service_url`). The challan service uses `USER_SERVICE_HOST` for its plate and ownership lookups (the user service holds the vehicle register).

**Kafka has two listeners,** because a client always reconnects to the address the broker *advertises*:
- `INTERNAL://kafka:29092` for containers (the inference producer, the challan consumer); also used between brokers.
- `EXTERNAL://localhost:9092` for tools on the host, published on `127.0.0.1` only.

**Evidence URLs** keep `MINIO_PUBLIC_ENDPOINT` (`localhost:9000`) in them only as an identifier. The inference service reads the object path from the URL and fetches the image from `minio:9000` itself.

## Images

| Image | Base | Notes |
|---|---|---|
| gateway, user, challan | `python:3.10-slim` | `pip install -r requirements.txt`, `COPY . .`, `CMD python app.py`. `.dockerignore` keeps out `.env`, tests and caches |
| inference | `ghcr.io/nvidia/deepstream:9.2-triton-multiarch` | Adds ffmpeg/codecs, builds the C++ YOLO parser into `/opt/traffic-sense/parser`, installs the API's requirements |

`.env` is never copied into an image. Configuration comes from `env_file: .env` at runtime. The Python images run as an unprivileged `appuser` (uid 10001). The inference image stays root because the DeepStream base image expects it.

**Credentials:**
- Postgres and MinIO credentials are read from `.env` through `${VAR:-default}` in the compose file (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`).
- The defaults are for local development only.
- MinIO's root login is also the services' access key; production would create a separate, limited MinIO user for the services.

## Postgres

[`infra/postgres/init.sql`](../infra/postgres/init.sql) creates `user_service_db`, `challan_service_db` and `inference_db`, each only if it is missing. Postgres runs init scripts only when the data folder is empty. For an existing volume, create a missing database by hand (see `services/README.md`).

Each service creates its own tables at startup (`create_tables()` in its lifespan). There are no migrations: the user seed's `--mode cold` recreates the user tables, and the challan tables are reset by dropping them (see `services/README.md`).

## MinIO layout (bucket `traffic-data`)

| Prefix | Written by | Read by |
|---|---|---|
| `raw_videos/` | uploaded by hand, tagged `data_category=self` | ML ingestion pipeline |
| `frames_for_labeling/` | ingestion pipeline | Roboflow upload |
| `datasets/` | training pipeline (cached Roboflow exports) | training pipeline |
| `violations/` | inference service (evidence crops) | inference `/evidence` route (staff only) |

The bucket is private. Evidence is only served through the authenticated route, which refuses any object outside `violations/`.

## Environment variables

Every key, with defaults, is in [`.env.example`](../.env.example). The frontend reads `frontend/.env.local` (see `frontend/.env.example`).

| Variable | Used by | Meaning |
|---|---|---|
| `ENVIRONMENT` | all | `local` (reload, `/docs`) or `production` (Secure cookie, no `/docs`) |
| `CORS_ALLOWED_ORIGINS` | gateway, inference | Frontend origins allowed to send cookies |
| `SECRET_KEY`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` | user (signs), gateway + inference (verify) | JWT signing |
| `JWT_ISSUER`, `JWT_AUDIENCE` | user, gateway, inference | JWT `iss` / `aud` claims |
| `*_SERVICE_PORT`, `API_GATEWAY_PORT` | all | Ports (8000–8005) |
| `USER/CHALLAN/INFERENCE_SERVICE_HOST` | gateway (all), challan (user service, for vehicles) | Where to reach each service: `localhost`, or the service name in Docker |
| `*_SERVICE_DB_URL` | each service | Its own Postgres database |
| `KAFKA_BOOTSTRAP_SERVERS`, `VIOLATION_TOPIC`, `KAFKA_CONSUMER_GROUP` | inference (produce), consumer | Kafka |
| `MINIO_ENDPOINT`, `MINIO_PUBLIC_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_SECURE`, `MINIO_BUCKET_NAME` | inference, ml | Object storage |
| `INFERENCE_FRAME_STRIDE`, `INFERENCE_OUTPUT_DIR`, `MAX_UPLOAD_MB`, `PIPELINE_TIMEOUT_SECONDS` | inference | Job defaults and limits |
| `ROBOFLOW_API_KEY`, `ROBOFLOW_WORKSPACE_NAME` | ml | Dataset labelling and download |
| `MAX_GATEWAY_BODY_KB` | gateway | Request body size cap (413 above it) |
| `POSTGRES_USER`, `POSTGRES_PASSWORD` | compose | Infrastructure credentials |
| `SEED_STAFF_PASSWORD` | user seed | Password for the seeded staff accounts |

## Local development vs Docker

| | Infrastructure | Services | Frontend |
|---|---|---|---|
| All in Docker | `make up` | (included) | `make frontend` |
| Develop one service | `make infra` (ports on 127.0.0.1) | `cd services/<name> && python app.py` (uses the `localhost` values in `.env`) | `make frontend` |

`make seed` runs on the host and reaches Postgres on `127.0.0.1:5432`. When you develop one service on the host while the rest run in Docker, the Docker services can't call it (they look for container names); run the services it talks to on the host as well.

The inference service needs the DeepStream image (GPU). Without a GPU, run everything else; uploads then fail at the pipeline step and the job is marked `failed`.
