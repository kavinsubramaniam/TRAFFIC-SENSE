from pathlib import Path

import cv2
from ultralytics import YOLO


ROOT_DIR = Path(__file__).resolve().parents[1]
INPUT_DIR = ROOT_DIR / "data" / "images"
OUTPUT_DIR = ROOT_DIR / "data" / "detections"
MODEL_PATH = ROOT_DIR / "model_artifacts" / "two_wheeler_detection" / "two_wheeler_detection_3.pt"
CONF_THRESHOLD = 0.25


def get_valid_detections(detections):
    valid_detections = []

    for box in detections.boxes:
        confidence = float(box.conf[0])
        if confidence < CONF_THRESHOLD:
            continue

        valid_detections.append((map(int, box.xyxy[0]), confidence))

    return valid_detections


def draw_detection(image, xyxy, confidence, color=(0, 255, 0)):
    x1, y1, x2, y2 = xyxy
    label = f"two_wheeler {confidence:.2f}"

    cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)
    cv2.putText(
        image,
        label,
        (x1, max(20, y1 - 10)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        color,
        2,
    )


def main():
    model = YOLO(str(MODEL_PATH))

    if not INPUT_DIR.exists():
        raise FileNotFoundError(f"Input directory not found: {INPUT_DIR}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    image_paths = [
        path
        for path in sorted(INPUT_DIR.iterdir())
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    ]

    saved_count = 0

    for image_path in image_paths:
        image = cv2.imread(str(image_path))
        if image is None:
            continue

        results = model.predict(source=image, verbose=False)[0]
        valid_detections = get_valid_detections(results)
        if not valid_detections:
            continue

        for index, (xyxy, confidence) in enumerate(valid_detections, start=1):
            annotated = image.copy()
            draw_detection(annotated, xyxy, confidence)

            output_name = image_path.stem
            if len(valid_detections) > 1:
                output_name = f"{output_name}_{index}"

            output_path = OUTPUT_DIR / f"{output_name}{image_path.suffix}"
            cv2.imwrite(str(output_path), annotated)
            saved_count += 1

    print(f"Saved {saved_count} images with detections to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()