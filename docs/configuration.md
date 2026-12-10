# Configuration files

What each YAML and config file controls. The files themselves also have inline comments.

| File | Format | Controls |
|---|---|---|
| `docker-compose.yaml` | Compose YAML | Every container: images, ports, volumes, dependencies |
| `.env.example` | dotenv | Every runtime setting (see [infrastructure.md](infrastructure.md#environment-variables)) |
| `infra/postgres/init.sql` | SQL | Creates the four databases |
| `services/inference_service/pipeline/deepstream/configs/pgie_two_wheeler.txt` | nvinferserver protobuf text | Primary detector |
| `services/inference_service/pipeline/deepstream/configs/sgie_helmet.txt` | nvinferserver protobuf text | Helmet model on vehicle crops |
| `services/inference_service/pipeline/triton/model_repository/*/config.pbtxt` | Triton protobuf text | Model inputs, outputs, runtime |
| `ml/configs/ingestion.yaml` | YAML | Frame extraction for labelling |
| `ml/configs/two_wheeler.yaml`, `helmet.yaml` | YAML | Training one model |
| `frontend/.env.example` | dotenv | Gateway and inference URLs for the browser |

## docker-compose.yaml

| Key | Meaning |
|---|---|
| `build: ./services/x` | Build the image from that folder's `Dockerfile` |
| `image:` | Name for the built image. `challan_consumer` reuses `traffic-sense-challan-service` with a different `command` |
| `x-docker-env: &docker-env` | A YAML anchor (any top-level `x-` key is ignored by Compose) holding container addresses: DB URLs with `postgres`, `kafka:29092`, `minio:9000`, `*_SERVICE_HOST` |
| `environment: *docker-env` | Use the anchor as this service's environment. `<<: *docker-env` merges it and adds more keys (inference adds `INFERENCE_OUTPUT_DIR`) |
| `env_file: .env` | Load every setting from `.env` at runtime (never baked into the image). `environment:` wins where both set a key |
| `ports: "8000:8000"` | Publish on every interface: public (only the gateway and inference) |
| `ports: "127.0.0.1:5432:5432"` | Publish to the host machine only (infrastructure, for dev tools) |
| no `ports:` | Private: reachable only from containers on the same network (user, challan, consumer) |
| `networks: default: name: trafficsense_backend` | The one private network every service joins; containers find each other by service name |
| `volumes:` | `./data/...` host folders keep data when containers are recreated |
| `depends_on: {postgres: {condition: service_healthy}}` | Start only after Postgres passes its health check |
| `healthcheck:` | `pg_isready` every 10 s, 5 retries |
| `gpus: all`, `shm_size: 1gb` | GPU access and shared memory for DeepStream |
| `restart: unless-stopped` | Restart on crash or reboot unless stopped by hand |

Kafka's KRaft keys: `KAFKA_PROCESS_ROLES: broker,controller` makes a single node run both roles (no ZooKeeper). The `*_REPLICATION_FACTOR: 1` keys are needed because a single node can't hold replicas.

Kafka's listeners:

| Key | Value | Meaning |
|---|---|---|
| `KAFKA_LISTENERS` | `INTERNAL://0.0.0.0:29092,EXTERNAL://0.0.0.0:9092,CONTROLLER://0.0.0.0:9093` | Sockets the broker opens |
| `KAFKA_ADVERTISED_LISTENERS` | `INTERNAL://kafka:29092,EXTERNAL://localhost:9092` | Address each kind of client is told to reconnect to: containers get `kafka:29092`, the host gets `localhost:9092` |
| `KAFKA_LISTENER_SECURITY_PROTOCOL_MAP` | all `PLAINTEXT` | No TLS (local setup) |
| `KAFKA_INTER_BROKER_LISTENER_NAME` | `INTERNAL` | Broker-to-broker traffic stays on the private network |

## DeepStream: pgie_two_wheeler.txt (primary detector)

`nvinferserver` runs a Triton model in-process. "PGIE" = primary GPU inference engine.

| Section / key | Value | Meaning |
|---|---|---|
| `unique_id` | 1 | This model's ID. The helmet model points at it with `operate_on_gie_id: 1` |
| `max_batch_size` | 1 | One frame per call (one video per job) |
| `backend.triton.model_name` | `two_wheeler_detector` | Folder in the model repository |
| `model_repo.root` | `../../triton/model_repository` | Relative to the config file |
| `strict_model_config` | true | Use `config.pbtxt` as written |
| `preprocess.maintain_aspect_ratio` + `symmetric_padding` | 1, 1 | Letterbox: scale without stretching and pad equally, the way YOLOv8 was trained |
| `normalize.scale_factor` | 1/255 | Pixel values 0–255 → 0–1 |
| `detection.custom_parse_bbox_func` | `NvDsInferParseYoloV8` | C++ function in `parser/yolo_parser.cpp` that decodes `[1, 5, 8400]` into boxes |
| `pre_threshold`, `nms.confidence_threshold` | 0.4 | Drop boxes below 40% confidence |
| `nms.iou_threshold` | 0.45 | Merge boxes that overlap more than 45% |
| `nms.topk` | 100 | Keep at most 100 per frame |
| `custom_lib.path` | `/opt/traffic-sense/parser/libnvds_yolo_parser.so` | The compiled parser (built in the Dockerfile) |
| `input_control.process_mode` | `PROCESS_MODE_FULL_FRAME` | Run on the whole frame |
| `input_control.interval` | 0 | Frames skipped between runs; overridden per job (`--interval stride-1`). The tracker fills the gaps |

## DeepStream: sgie_helmet.txt (secondary classifier)

"SGIE" = secondary engine: runs on the objects the primary found, not on the whole frame.

| Key | Value | Meaning |
|---|---|---|
| `unique_id` | 2 | `run_pipeline.py` reads helmet labels from component 2 |
| `classification.custom_parse_classifier_func` | `NvDsInferClassifyHelmet` | The helmet model is a detector; this C++ function reduces its output to one label per crop (`no_helmet` if any rider lacks one) |
| `classification.threshold` | 0.35 | Minimum score for a label |
| `process_mode` | `PROCESS_MODE_CLIP_OBJECTS` | Run on crops of detected objects |
| `operate_on_gie_id`, `operate_on_class_ids` | 1, [0] | Only two-wheelers from the primary detector |
| `secondary_reinfer_interval` | 10 | Re-classify the same tracked vehicle every 10 frames, not every frame |
| `bbox_filter.min_width/min_height` | 24, 48 | Skip vehicles too small to see a helmet |

The tracker sits between the two (`nvtracker`, NvDCF). It gives each vehicle a stable ID, which lets the helmet model skip re-classifying and lets the violation rule count frames per vehicle.

## Triton: config.pbtxt

| Key | Value | Meaning |
|---|---|---|
| `name` | `two_wheeler_detector` / `helmet_detector` | Must match the folder name and `model_name` in the DeepStream config |
| `platform` | `onnxruntime_onnx` | Run `1/model.onnx` with ONNX Runtime (`1` is the version) |
| `max_batch_size` | 0 | The batch dimension is written into `dims` (fixed batch 1) |
| `input.dims` | `[1,3,640,640]` | Batch, RGB, height, width |
| `output.dims` | `[1,5,8400]` / `[1,6,8400]` | 4 box values + one score per class, for 8400 candidate boxes (YOLOv8 at 640) |
| `instance_group.kind` | `KIND_GPU` | Run on the GPU |

The ML export step checks that the ONNX output is `[1, 4 + num_classes, 8400]` (the shape this file declares) before `--deploy` copies it in, so a mismatched model is never deployed.

## ml/configs/ingestion.yaml

| Key | Meaning |
|---|---|
| `video_prefix: raw_videos` | MinIO prefix holding the source videos |
| `tag_key`, `tag_value` | Only videos tagged `data_category=self` are ingested |
| `frame_stride: 100` | Keep every 100th frame (consecutive frames are near duplicates) |
| `frames_prefix` | Where extracted frames are written in MinIO |
| `roboflow_project` | Roboflow project the frames are uploaded to for labelling |
| `upload_log` | CSV of uploaded videos, so a video is never ingested twice |

## ml/configs/two_wheeler.yaml and helmet.yaml

| Key | Meaning |
|---|---|
| `name` | Run name in MLflow |
| `roboflow_project`, `dataset_version` | Which labelled dataset to train on |
| `num_classes` | 1 (two_wheeler) or 2 (helmet, no_helmet); checked against the ONNX output |
| `triton_model` | Which model folder `--deploy` writes to |
| `base_model` | Pretrained YOLO weights to fine-tune |
| `epochs`, `patience` | Training length; stop early after `patience` epochs without improvement |
| `imgsz: 640` | Must match the Triton input size |
| `batch`, `workers`, `device` | GPU memory and data-loading settings |
| `export_opset` | ONNX opset for the export |

Command-line flags (`--epochs`, `--fraction`, `--deploy`) override the file for one run; see [ml/README.md](../ml/README.md).
