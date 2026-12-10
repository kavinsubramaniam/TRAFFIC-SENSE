# TrafficSense

TrafficSense finds two-wheeler riders without helmets in traffic videos and turns each case into a reviewable violation and, once staff confirm it, a challan (fine).

- **Staff** upload videos, review the detected violations with their evidence images, type the number plate they read from the evidence, and confirm or reject.
- **Citizens** sign in to see their vehicles and challans.
- **ML** pipelines label new data and retrain the two models that the video pipeline serves.

## Architecture

```mermaid
flowchart LR
    B[Browser<br/>React :5173]
    subgraph public[" Public ports "]
        G[API Gateway :8000<br/>verifies JWT cookie]
        I[Inference Service :8004<br/>DeepStream + Triton, GPU]
    end
    subgraph private[" Private Docker network: no published ports "]
        U[User Service<br/>users + vehicles]
        C[Challan Service]
        CC[Challan Consumer]
        PG[(Postgres)]
        K[[Kafka]]
        M[(MinIO)]
    end

    B -- "all API calls (cookie)" --> G
    B -- "video upload, direct (cookie)" --> I
    G --> U & C
    G -- "jobs, evidence" --> I
    C -- "plate check, citizen's vehicles" --> U
    I -- "violation event (no plate)" --> K --> CC
    I -- "evidence crop" --> M
    U & V & C & CC & I --> PG
```

- **The gateway authenticates; each service authorizes.** The gateway verifies the HTTP-only JWT cookie and forwards `X-User-Id` and `X-User-Role`. Every route declares the roles it allows.
- **Videos skip the gateway.** The browser uploads straight to the inference service, which verifies the same cookie itself. Large uploads never block the gateway.
- **Inference is asynchronous.** An upload returns a queued job at once. DeepStream runs in the background, and violations go to Kafka. The challan consumer stores them for staff review.
- **The verifier enters the number plate (human in the loop).** The pipeline doesn't read plates. The verifier reads the plate from the evidence image and types it when confirming. It must be a registered vehicle, and the challan goes to that vehicle's owner.
- **Only two ports are public.** The gateway (`:8000`) and the inference upload (`:8004`). Every other service is reachable only inside the private Docker network. Postgres, Kafka and MinIO are bound to `127.0.0.1` for development tools.

Details: [docs/architecture.md](docs/architecture.md).

## Quick start

You need Docker with the NVIDIA Container Toolkit (for the inference service), Python 3.10 and Node 18+.

```bash
make setup        # .env from .env.example, Python venv, frontend packages
```

```bash
make up           # build and start the whole backend in Docker
```

```bash
make seed         # test citizens, staff and vehicles (prints the logins)
```

```bash
make frontend     # http://localhost:5173
```

Sign in as staff with `admin@trafficsense.in` / `password123`, or as a citizen with a driving licence number printed by `make seed`.

Run `make help` for every command, and `make test` to run all unit tests (no database or GPU needed).

## Repository map

```
├── frontend/                  React + TypeScript (Vite) single-page app
├── services/
│   ├── api_gateway/           cookie auth + request forwarding
│   ├── user_service/          login, profile, logout (JWT cookie) + vehicle register
│   ├── challan_service/       violation review + challans, Kafka consumer
│   └── inference_service/     video jobs; pipeline/ holds DeepStream + Triton models
├── ml/                        ZenML pipelines: frame ingestion, training, ONNX export
├── infra/postgres/init.sql    creates the per-service databases
├── docs/                      architecture, infrastructure, configuration, study guide
├── docker-compose.yaml        whole backend
├── Makefile                   common commands
└── .env.example               every setting, documented
```

## Documentation

| Document | What's in it |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Components, request flows, auth and roles, data stores, future plans |
| [docs/infrastructure.md](docs/infrastructure.md) | Docker Compose services, networking, volumes, environment variables |
| [docs/configuration.md](docs/configuration.md) | Every YAML and config file explained, field by field |
| [docs/study-guide.md](docs/study-guide.md) | Reading order, design decisions and interview questions |
| [docs/technology-stack.md](docs/technology-stack.md) | Every technology, library and method: why, alternatives, trade-offs |
| [docs/code-style.md](docs/code-style.md) | The comment and docstring format every source file follows |
| [services/README.md](services/README.md) | Per-service routes and how to run each service |
| [services/inference_service/pipeline/deepstream/README.md](services/inference_service/pipeline/deepstream/README.md) | The DeepStream video pipeline |
| [ml/README.md](ml/README.md) | Ingestion and training pipelines |
