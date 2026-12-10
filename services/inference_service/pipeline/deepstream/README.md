# TrafficSense DeepStream pipeline

Detects two-wheelers in a video, tracks each one, labels it `helmet` or
`no_helmet`, and writes an annotated MP4. Everything runs on the GPU inside
the DeepStream 9.2 container; both models are served by Triton in-process.

```
video ─► decode ─► nvstreammux ─► PGIE ─► nvtracker ─► SGIE ─► nvdsosd ─► H.264 ─► MP4
          (NVDEC)   1920x1080     two-     NvDCF       helmet   draw boxes  (NVENC)
                                  wheeler  track IDs   per crop
```

| Stage | Element | What it does |
|---|---|---|
| Decode | `uridecodebin` | Reads the MP4 and decodes H.264 on the GPU |
| Batch | `nvstreammux` | Scales frames to 1920x1080 |
| Detect | `nvinferserver` (PGIE) | `two_wheeler_detector` on the full frame |
| Track | `nvtracker` | NvDCF; gives each vehicle a stable ID |
| Classify | `nvinferserver` (SGIE) | `helmet_detector` on each vehicle crop, re-run every 10 frames per ID |
| Draw | `nvdsosd` | Boxes: green = helmet, red = no helmet, yellow = not known yet |
| Encode | `nvv4l2h264enc` + `qtmux` | Writes the output MP4 |

## Files

```
services/inference_service/pipeline/
├── triton/model_repository/      Triton models (ONNX), written by `ml --deploy`
│   ├── two_wheeler_detector/     YOLOv8, 1 class, output [1, 5, 8400]
│   └── helmet_detector/          YOLOv8, 2 classes (helmet, no_helmet), output [1, 6, 8400]
└── deepstream/
    ├── src/run_pipeline.py       Builds and runs the pipeline; colors boxes, writes events
    ├── src/violation_rules.py    Per-track counts and the violation rule (plain Python, unit tested)
    ├── parser/yolo_parser.cpp    Turns YOLOv8 output into boxes and helmet labels (built in the Dockerfile)
    └── configs/
        ├── pgie_two_wheeler.txt  Primary detector (nvinferserver)
        ├── sgie_helmet.txt       Helmet model on vehicle crops (nvinferserver)
        └── labels_two_wheeler.txt
```

The YOLOv8 output is decoded in C++ by `nvinferserver` itself
(`custom_parse_bbox_func`), so detections are native DeepStream objects. NMS,
scaling back to the frame, and tracking all happen in DeepStream with no
Python on the hot path. The helmet model is a detector, so its parser reduces
the crop's output to one label: `no_helmet` if any rider has no helmet,
otherwise `helmet`.

## Run on its own

The pipeline ships inside the inference service image
(`services/inference_service/Dockerfile`: DeepStream 9.2 + Triton + the
built parser). From the project root:

```bash
docker build -t traffic-sense-inference services/inference_service
```

```bash
docker run --rm --gpus all -v "$PWD/data":/data traffic-sense-inference \
  python3 pipeline/deepstream/src/run_pipeline.py \
  --input /data/videos/video119.mp4 --output /data/video119_annotated.mp4 --events /data/video119.jsonl
```

Options:

| Flag | Meaning |
|---|---|
| `--events PATH` | Write violations and a summary, one JSON object per line |
| `--interval N` | Skip N frames between detector runs; the tracker fills the gaps |

Events file for video119. Violations are written at the end of the video,
one per violator, each with its best evidence candidates:

```
{"type": "violation", "violation_type": "no_helmet", "track_id": 8, "confidence": 0.756, "stream_size": [1920, 1080], "candidates": [{"frame_index": 690, "bbox": [97, 520, 366, 456]}, {"frame_index": 695, "bbox": [9, 484, 341, 492]}, {"frame_index": 685, "bbox": [253, 502, 304, 432]}]}
{"type": "violation", "violation_type": "no_helmet", "track_id": 11, "confidence": 0.816, "stream_size": [1920, 1080], "candidates": [{"frame_index": 900, "bbox": [138, 521, 317, 409]}, {"frame_index": 905, "bbox": [6, 490, 300, 486]}, {"frame_index": 895, "bbox": [311, 518, 257, 372]}]}
{"type": "summary", "frames": 1114, "detections": 1526, "vehicles": 12, "violations": 2}
```

`frame_index` counts frames of the input video (the pipeline sees every frame
once), and `bbox` is in stream pixels (`stream_size`), so the inference service
can scale it to the original video's resolution.

## Violation rule

`Track` in `violation_rules.py` keeps the counts for one track ID
(`run_pipeline.py` keeps one per vehicle). A vehicle becomes a violator when it
has been tracked for at least 10 frames, labelled `no_helmet` on at least 15 of
them, and more often `no_helmet` than `helmet`. Once met, it stays a violator.
The helmet label is re-checked every 10 frames, so this needs about two
separate `no_helmet` results.

## Evidence selection

The verifier reads the number plate from the evidence image, so it has to be
the best view the camera recorded:

1. **Candidates (here).** On every frame the detector ran (not tracker-only
   frames, whose boxes are predictions), `Track` scores the vehicle as
   *box area x confidence*. It keeps the top 3, at least 5 frames apart. A
   bigger box means the vehicle is closer, so the plate covers more pixels.
2. **Reported at the end of the video,** so the candidates cover the whole
   track. Vehicles are usually biggest just before they leave the frame, long
   after the rule was first met.
3. **Picked in the inference service** (`pipeline_runner.best_evidence`). It
   decodes only the candidate frames from the **original upload** (full
   resolution, e.g. 4K, nothing drawn on it), scales each box from 1920x1080,
   and keeps the crop with the highest *sharpness x area*. Sharpness is the
   Laplacian variance, which drops when a frame is motion-blurred.

For video119 this took the evidence from a 96x268 crop of the annotated
1080p video to about 1200x1600 pixels from the 4K source.

## Tuning

| Setting | Where | Default |
|---|---|---|
| Detection confidence | `pgie_two_wheeler.txt` → `pre_threshold`, `nms.confidence_threshold` | 0.4 |
| NMS overlap | `pgie_two_wheeler.txt` → `nms.iou_threshold` | 0.45 |
| Helmet confidence | `sgie_helmet.txt` → `classification.threshold` | 0.35 |
| Smallest vehicle checked for a helmet | `sgie_helmet.txt` → `bbox_filter` | 24x48 px |
| Helmet re-check interval per vehicle | `sgie_helmet.txt` → `secondary_reinfer_interval` | 10 frames |
| Processing resolution | `run_pipeline.py` → `STREAM_WIDTH/HEIGHT` | 1920x1080 |

## How the inference service uses it

`services/inference_service` runs in an image built on top of this one and
calls the pipeline once per uploaded video:

```
POST :8004/inference_service/process/video   (direct from the browser)
  └─ services/inference_service.py  run_video_job   (background task)
       ├─ services/pipeline_runner.py   runs run_pipeline.py as a subprocess
       │                                → annotated.mp4 + events.jsonl
       ├─ best_evidence                 sharpest candidate, cut from the ORIGINAL video
       └─ for each violation (report_violation):
            EvidenceStorageService      upload the crop to MinIO (violations/..., JPEG q95)
            ViolationEventProducer      publish to Kafka → challan_consumer
```

The job's `frame_stride` becomes `--interval stride-1`.
