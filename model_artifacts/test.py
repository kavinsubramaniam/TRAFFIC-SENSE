import cv2
import numpy as np
from ultralytics import YOLO

# ---------------------------
# CONFIG
# ---------------------------
VIDEO_PATH = "/home/kavin/Projects/ML_projects/ML00-LEARNING/Triton/data/videos/video110.mp4"
OUTPUT_PATH = "output.mp4"

TWO_WHEELER_MODEL_PATH = "./two_wheeler_detection/two_wheeler_detection_3.pt"
HELMET_MODEL_PATH = "./helmet_detection/helmet_detection_2.pt"

CONF_THRESHOLD = 0.4

# ---------------------------
# LOAD MODELS
# ---------------------------
two_wheeler_model = YOLO(TWO_WHEELER_MODEL_PATH)
helmet_model = YOLO(HELMET_MODEL_PATH)

# ---------------------------
# VIDEO SETUP
# ---------------------------
cap = cv2.VideoCapture(VIDEO_PATH)

width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
fps = cap.get(cv2.CAP_PROP_FPS)

fourcc = cv2.VideoWriter_fourcc(*"mp4v")
out = cv2.VideoWriter(OUTPUT_PATH, fourcc, fps, (width, height))

# ---------------------------
# PROCESS VIDEO
# ---------------------------
while True:
    ret, frame = cap.read()
    if not ret:
        break

    orig = frame.copy()

    # ---------------------------
    # TWO WHEELER DETECTION
    # ---------------------------
    results_tw = two_wheeler_model(frame)[0]

    for box in results_tw.boxes:
        conf = float(box.conf[0])
        if conf < CONF_THRESHOLD:
            continue

        x1, y1, x2, y2 = map(int, box.xyxy[0])

        # Draw two-wheeler bbox
        cv2.rectangle(orig, (x1, y1), (x2, y2), (0, 255, 0), 2)
        cv2.putText(orig, f"TW {conf:.2f}", (x1, y1 - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        # ---------------------------
        # HEAD CROP (IMPORTANT)
        # ---------------------------
        h = y2 - y1
        head_y2 = y1 + int(0.3 * h)

        x_margin = int(0.1 * (x2 - x1))

        crop = frame[
            max(0, y1):max(0, head_y2),
            max(0, x1 + x_margin):min(width, x2 - x_margin)
        ]

        if crop.size == 0:
            continue

        # ---------------------------
        # HELMET DETECTION
        # ---------------------------
        results_h = helmet_model(crop)[0]

        for h_box in results_h.boxes:
            h_conf = float(h_box.conf[0])
            if h_conf < CONF_THRESHOLD:
                continue

            cx1, cy1, cx2, cy2 = map(int, h_box.xyxy[0])

            # Convert crop coords → original frame coords
            abs_x1 = x1 + x_margin + cx1
            abs_y1 = y1 + cy1
            abs_x2 = x1 + x_margin + cx2
            abs_y2 = y1 + cy2

            # Draw helmet bbox
            cv2.rectangle(orig, (abs_x1, abs_y1), (abs_x2, abs_y2), (255, 0, 0), 2)
            cv2.putText(orig, f"Helmet {h_conf:.2f}", (abs_x1, abs_y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)

    # ---------------------------
    # WRITE FRAME
    # ---------------------------
    out.write(orig)

# ---------------------------
# CLEANUP
# ---------------------------
cap.release()
out.release()

print("✅ Output saved to:", OUTPUT_PATH)