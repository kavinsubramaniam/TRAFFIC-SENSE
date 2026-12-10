"""
MODULE: run_pipeline.py

Purpose:
    TrafficSense DeepStream pipeline: detect, track and classify riders in one video.

    Reads a video, detects two-wheelers, tracks them, labels each one "helmet"
    or "no_helmet", and writes an annotated MP4.

        video file -> decode -> nvstreammux -> PGIE (two-wheeler detector)
                   -> nvtracker (NvDCF) -> SGIE (helmet, per vehicle crop)
                   -> nvdsosd (draw) -> H.264 encode -> MP4

    Both models run through Triton inside DeepStream (nvinferserver). All model
    output parsing happens in C++ (parser/yolo_parser.cpp); this script only
    builds the pipeline, applies the violation rule and styles the boxes.

    Started as a child process by services/pipeline_runner.py, one per job:

        python run_pipeline.py --input in.mp4 --output out.mp4 --events events.jsonl

Responsibilities:
    - Return the helmet classifier's label for one object, or None
      (helmet_label).
    - Color each box by helmet status and report violations (Annotator).
    - Create the DeepStream pipeline for one video file (build_pipeline).
    - Return a video file's duration in seconds (via ffprobe) (duration).
    - Make the output play at the source's real speed (fix_timing).
    - Parse the arguments, run the pipeline to the end and write the summary
      (main).
"""

import argparse
import json
import subprocess
import traceback
from pathlib import Path

from pyservicemaker import BatchMetadataOperator, Pipeline, Probe, osd

from violation_rules import Track

CONFIGS = Path(__file__).resolve().parents[1] / "configs"

# Riders are small, so frames are processed at 1080p (not 720p) to give the
# helmet model crops big enough to classify. The source video is 4K.
STREAM_WIDTH, STREAM_HEIGHT = 1920, 1080
# NVIDIA's multi-object tracker library and its stock NvDCF performance config.
TRACKER_LIB = "/opt/nvidia/deepstream/deepstream/lib/libnvds_nvmultiobjecttracker.so"
TRACKER_CONFIG = (
    "/opt/nvidia/deepstream/deepstream/samples/configs/deepstream-app/"
    "config_tracker_NvDCF_perf.yml"
)

HELMET_GIE_ID = 2  # unique_id in sgie_helmet.txt
UNTRACKED = 0xFFFFFFFFFFFFFFFF  # object_id DeepStream gives objects the tracker hasn't assigned

# Box colors (RGBA, 0-1).
GREEN = osd.Color(0.0, 1.0, 0.0, 1.0)
RED = osd.Color(1.0, 0.0, 0.0, 1.0)
YELLOW = osd.Color(1.0, 1.0, 0.0, 1.0)  # helmet status not known yet


def helmet_label(obj):
    """
    Purpose:
        Return the helmet classifier's label for one object, or None.

        The SGIE attaches its result as a classifier item tagged with its
        unique_id; other components could attach their own, so it is matched by ID.

    Inputs:
        obj:
            A DeepStream object's metadata.

    Process:
        1. Go through the object's classifier results.
        2. Skip any not produced by the helmet SGIE (HELMET_GIE_ID).
        3. Return the first label found, or None.

    Output:
        "helmet", "no_helmet", or None when not classified yet.
    """
    for classifier in obj.classifier_items:
        if classifier.unique_component_id != HELMET_GIE_ID:
            continue
        for i in range(classifier.n_labels):
            return classifier.get_label_info(i).label
    return None


class Annotator(BatchMetadataOperator):
    """
    Purpose:
        Color each box by helmet status and report violations.

        Attached as a probe after the SGIE, so it sees every tracked vehicle with
        its track ID and helmet label on every frame. It keeps a Track (counts and
        evidence candidates) per vehicle. At the end of the video each violator is
        written once, as one JSON line in the events file, with its best evidence
        candidates.

    Attributes:
        events_file:
            Open file for the JSON-lines events, or None.

        frames:
            Frames seen so far.

        detections:
            Object boxes seen so far.

        tracks:
            Track per tracker object ID.

        violations:
            Violators reported.

    Main operations:
        - handle_metadata(): process one batch of frame metadata (called by
          DeepStream per batch).
        - report_violations(): write one event per violator, after the whole
          video was seen.
        - summary(): report the violators, then write and print the summary
          line.

    Lifecycle:
        Created once per video in main(), attached as a probe on the SGIE,
        called by DeepStream for every batch until the end of the stream, and
        then asked for its summary.
    """

    def __init__(self, events_file=None):
        """
        Purpose:
            Start the counters and the per-vehicle tracks.

        Inputs:
            events_file:
                Open file for JSON-lines events, or None to only print.

        Process:
            1. Keep the events file.
            2. Set the frame, detection and violation counters to zero and
               start with no tracks.

        Output:
            None.
        """
        super().__init__()
        self.events_file = events_file
        self.frames = 0
        self.detections = 0
        self.tracks: dict[int, Track] = {}
        self.violations = 0

    def handle_metadata(self, batch_meta):
        """
        Purpose:
            Process one batch of frame metadata (called by DeepStream per batch).

            An exception escaping a probe stalls the pipeline with only a vague
            nvinferserver error, so the real traceback is printed and the pipeline
            keeps going.

        Inputs:
            batch_meta:
                DeepStream's metadata for one batch.

        Process:
            1. Run _annotate on the batch.
            2. Print the traceback of any error instead of letting it escape
               the probe.

        Output:
            None.
        """
        # An exception escaping a probe stalls the pipeline with only a vague
        # nvinferserver error, so print the real traceback and keep going.
        try:
            self._annotate(batch_meta)
        except Exception:
            traceback.print_exc()

    def _annotate(self, batch_meta):
        """
        Purpose:
            Update tracks and box styles for every object in the batch.

        Inputs:
            batch_meta:
                DeepStream's metadata for one batch (one frame here).

        Process:
            1. For each frame, take its 0-based index and count it.
            2. For each tracked object, record its label, confidence and box in
               its Track and re-check the violation rule.
            3. Color the box by helmet status and label it with the track ID
               and status.
            4. Every 500 frames, print progress.

        Output:
            None.
        """
        for frame in batch_meta.frame_items:
            frame_index = self.frames  # 0-based, matches the output video
            self.frames += 1
            for obj in frame.object_items:
                self.detections += 1
                track_id = int(obj.object_id)
                label = helmet_label(obj)

                # Only tracked objects count: an untracked box can't be followed
                # across frames, so it can't satisfy the rule.
                if track_id != UNTRACKED:
                    r = obj.rect_params
                    bbox = (round(r.left), round(r.top), round(r.width), round(r.height))
                    track = self.tracks.setdefault(track_id, Track())
                    track.observe(label, float(obj.confidence), frame_index, bbox)
                    track.update_violation()

                # Style the box drawn by nvdsosd later in the pipeline.
                color = {"no_helmet": RED, "helmet": GREEN}.get(label, YELLOW)
                obj.rect_params.border_color = color
                obj.rect_params.border_width = 3
                text = obj.text_params
                text.display_text = (
                    f"#{track_id if track_id != UNTRACKED else '-'} "
                    f"{label or 'checking'}"
                ).encode("ascii")

            if self.frames % 500 == 0:
                print(f"[progress] frames={self.frames} "
                      f"vehicles={len(self.tracks)} "
                      f"violators={sum(t.violation for t in self.tracks.values())}", flush=True)

    def report_violations(self):
        """
        Purpose:
            Write one event per violator, after the whole video was seen.

            Waiting for the end means each vehicle's evidence candidates cover its
            entire track: it is usually biggest just before it leaves the frame, long
            after the rule was first met.

        Inputs:
            None.

        Process:
            1. Go through the tracks in ID order and skip non-violators.
            2. Write one violation record per violator with its confidence,
               stream size and candidate frames.
            3. Print the candidate frames of each.

        Output:
            None.
        """
        for track_id, track in sorted(self.tracks.items()):
            if not track.violation:
                continue
            self.violations += 1
            self._write({
                "type": "violation",
                "violation_type": "no_helmet",
                "track_id": track_id,
                "confidence": round(track.confidence, 3),
                "stream_size": [STREAM_WIDTH, STREAM_HEIGHT],
                "candidates": [{"frame_index": c.frame_index, "bbox": list(c.bbox)} for c in track.candidates],
            })
            frames = [c.frame_index for c in track.candidates]
            print(f"[violation] track={track_id} candidate frames={frames}", flush=True)

    def summary(self):
        """
        Purpose:
            Report the violators, then write and print the summary line.

        Inputs:
            None.

        Process:
            1. Report the violators.
            2. Write the summary record (frames, detections, vehicles,
               violations) and print it.

        Output:
            None.
        """
        self.report_violations()
        result = {
            "type": "summary",
            "frames": self.frames,
            "detections": self.detections,
            "vehicles": len(self.tracks),
            "violations": self.violations,
        }
        self._write(result)
        print(f"[summary] {json.dumps(result)}", flush=True)

    def _write(self, record):
        """
        Purpose:
            Append one JSON record to the events file (flushed at once, so a
            crash keeps it).

        Inputs:
            record:
                A JSON-serializable dict.

        Process:
            1. If there is an events file, write the record as one JSON line
               and flush.

        Output:
            None.
        """
        if self.events_file:
            self.events_file.write(json.dumps(record) + "\n")
            self.events_file.flush()


def build_pipeline(input_path: Path, output_path: Path, interval: int = 0) -> Pipeline:
    """
    Purpose:
        Create the DeepStream pipeline for one video file.

    Inputs:
        input_path:
            The video to read.

        output_path:
            The annotated MP4 to write.

        interval:
            Frames to skip between detector runs; the tracker fills the gaps
            (stride N -> interval N-1).

    Process:
        1. Add the elements in order: decoder, stream muxer (1080p batches),
           PGIE, tracker, SGIE, converters, on-screen display, H.264 encoder,
           parser, MP4 muxer, file sink.
        2. Link the decoder to the muxer by pad template (its pad appears only
           at runtime).
        3. Link the rest of the elements in a chain and return the pipeline.

    Output:
        The linked, not yet started, pipeline.
    """
    pipeline = Pipeline("traffic-sense")
    (
        pipeline
        # Picks the right demuxer/decoder for the file; H.264/H.265 decode on the GPU (NVDEC).
        .add("uridecodebin", "src", {"uri": input_path.resolve().as_uri()})
        # Every DeepStream element after this works on batches; we batch one
        # video. Frames are scaled (stretched, not letterboxed) to 1920x1080, so
        # all boxes downstream are in these "stream" coordinates.
        .add("nvstreammux", "mux", {
            "batch-size": 1,
            "width": STREAM_WIDTH,
            "height": STREAM_HEIGHT,
            "batched-push-timeout": 40000,  # µs to wait for a full batch before pushing anyway
        })
        # PGIE: the two-wheeler detector, run every (interval + 1) frames.
        .add("nvinferserver", "pgie", {
            "config-file-path": str(CONFIGS / "pgie_two_wheeler.txt"),
            "interval": interval,
        })
        # Gives each vehicle a stable object_id across frames. It runs on a
        # downscaled 640x384 copy (faster); boxes are still reported in stream pixels.
        .add("nvtracker", "tracker", {
            "ll-lib-file": TRACKER_LIB,
            "ll-config-file": TRACKER_CONFIG,
            "tracker-width": 640,
            "tracker-height": 384,
        })
        # SGIE: the helmet model, run on each tracked vehicle's crop.
        .add("nvinferserver", "sgie", {
            "config-file-path": str(CONFIGS / "sgie_helmet.txt"),
        })
        # The annotator probe is attached to the sgie output (see main): by then
        # each object has its track ID and helmet label.
        .add("nvvideoconvert", "convert_in")   # to RGBA, the format nvdsosd draws on
        .add("nvdsosd", "osd")
        .add("nvvideoconvert", "convert_out")  # back to NV12 for the hardware encoder
        .add("nvv4l2h264enc", "encoder", {"bitrate": 4000000})  # NVENC, 4 Mbit/s
        .add("h264parse", "parser")
        .add("qtmux", "muxer")  # MP4 container
        .add("filesink", "sink", {"location": str(output_path), "sync": False})  # as fast as possible, not real time
    )
    # uridecodebin creates its video pad only once it has read the file, and the
    # muxer has one request pad per input stream ("sink_%u"), so this link is
    # made by pad template rather than as a plain element-to-element link.
    pipeline.link(("src", "mux"), ("", "sink_%u"))
    pipeline.link(
        "mux", "pgie", "tracker", "sgie", "convert_in", "osd",
        "convert_out", "encoder", "parser", "muxer", "sink",
    )
    return pipeline


def duration(path: Path) -> float:
    """
    Purpose:
        Return a video file's duration in seconds (via ffprobe).

    Inputs:
        path:
            A video file.

    Process:
        1. Run ffprobe to print the container duration.
        2. Return it as a float (raise if ffprobe fails).

    Output:
        A video file's duration in seconds (via ffprobe).
    """
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def fix_timing(source: Path, output: Path):
    """
    Purpose:
        Make the output play at the source's real speed.

        Phone videos are variable frame rate. nvstreammux then stamps frames at a
        fixed 30 fps, so a 20 s, 54 fps clip comes out 37 s long. The timestamps are
        rescaled to the source duration (a remux, no re-encode).

    Inputs:
        source:
            The original video.

        output:
            The annotated MP4, replaced in place.

    Process:
        1. Compute source duration / output duration.
        2. Stop if they already match within 1%.
        3. Remux the output with its timestamps scaled by that factor, then
           replace the original.

    Output:
        None.
    """
    scale = duration(source) / duration(output)
    if abs(scale - 1) < 0.01:
        return
    fixed = output.with_suffix(".fixed.mp4")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-itsscale", f"{scale:.6f}",
         "-i", str(output), "-c", "copy", str(fixed)],
        check=True,
    )
    fixed.replace(output)


def main():
    """
    Purpose:
        Parse the arguments, run the pipeline to the end and write the summary.

    Inputs:
        None.

    Process:
        1. Parse --input, --output, --events and --interval; stop if the input
           is missing.
        2. Build the pipeline and attach the Annotator probe after the SGIE.
        3. Run it to the end of the video.
        4. Fix the output's timing, then write the summary.
        5. Close the events file.

    Output:
        None.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, required=True, help="video file to process")
    parser.add_argument("--output", type=Path, required=True, help="annotated MP4 to write")
    parser.add_argument("--events", type=Path, default=None,
                        help="write violations and a summary here, one JSON per line")
    parser.add_argument("--interval", type=int, default=0,
                        help="frames to skip between detector runs")
    args = parser.parse_args()

    if not args.input.is_file():
        raise SystemExit(f"Input video not found: {args.input}")
    args.output.parent.mkdir(parents=True, exist_ok=True)

    print(f"[start] {args.input} -> {args.output}", flush=True)
    events_file = open(args.events, "w") if args.events else None
    try:
        annotator = Annotator(events_file)
        pipeline = build_pipeline(args.input, args.output, args.interval)
        # The probe runs on the SGIE's output: track IDs and helmet labels are set.
        pipeline.attach("sgie", Probe("annotator", annotator))
        pipeline.start().wait()  # blocks until the end of the video
        fix_timing(args.input, args.output)
        annotator.summary()
    finally:
        if events_file:
            events_file.close()
    print(f"[done] wrote {args.output}", flush=True)


if __name__ == "__main__":
    main()
