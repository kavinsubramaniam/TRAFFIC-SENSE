# TrafficSense: every common command in one place. Run `make help`.
PY ?= $(CURDIR)/.venv/bin/python

.PHONY: help setup infra up down logs seed test frontend train

help:            ## List the commands
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

setup:           ## Create .env, the Python venv and frontend packages
	test -f .env || cp .env.example .env
	test -d .venv || python3 -m venv .venv
	$(PY) -m pip install -r requirements.txt
	cd frontend && npm install

infra:           ## Start Postgres, Kafka and MinIO only (run services locally)
	docker compose up -d postgres kafka minio

up:              ## Build and start the whole backend in Docker
	docker compose up -d --build

down:            ## Stop everything
	docker compose down

logs:            ## Follow the application logs
	docker compose logs -f api_gateway user_service challan_service challan_consumer inference_service

seed:            ## Seed test data: citizens, staff and their vehicles
	cd services/user_service && $(PY) -m scripts.seed_db --mode cold

test:            ## Run every unit test suite
	./run_tests.sh

frontend:        ## Start the frontend dev server on :5173
	cd frontend && npm run dev

train:           ## Train a model: make train MODEL=helmet (or two_wheeler)
	cd ml && $(PY) -m scripts.run_training --config configs/$(MODEL).yaml
