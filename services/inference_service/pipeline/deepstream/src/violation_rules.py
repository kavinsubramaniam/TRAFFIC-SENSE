"""
MODULE: violation_rules.py

Purpose:
    The violation rule: when a tracked two-wheeler counts as "no helmet".

    For each tracked vehicle the pipeline calls Track.observe() on every frame.
    A Track counts how often each helmet label was seen, decides when the
    vehicle is a violator (and then stays one), and remembers the frames that
    would make the best evidence image.

    Kept free of DeepStream imports so it can be unit tested anywhere.

Responsibilities:
    - A frame that could become the evidence image (Candidate).
    - What the pipeline has seen of one tracked vehicle (Track).
"""

from dataclasses import dataclass, field

# A vehicle must be tracked for at least this many frames ...
MIN_TRACK_FRAMES = 10
# ... and labelled "no_helmet" on at least this many of them.
MIN_NO_HELMET_FRAMES = 15

# Evidence candidates kept per vehicle; the inference service picks the
# sharpest of them. Candidates are at least MIN_CANDIDATE_GAP frames apart so
# they are different moments, not near-copies (one may be motion-blurred).
TOP_CANDIDATES = 3
MIN_CANDIDATE_GAP = 5


@dataclass
class Candidate:
    """
    Purpose:
        A frame that could become the evidence image.

    Attributes:
        frame_index:
            Frame number in the video (0-based).

        bbox:
            x, y, width, height in stream pixels (1920x1080).

        score:
            Box area x detector confidence.

    Main operations:
        None: it only holds data.

    Lifecycle:
        Created by Track.offer_candidate() when a frame is among the best
        views; replaced by better ones as the vehicle is seen, and written out
        in the violation record at the end of the video.
    """

    frame_index: int
    bbox: tuple[int, int, int, int]  # x, y, width, height in stream pixels
    score: float                     # box area x detector confidence


@dataclass
class Track:
    """
    Purpose:
        What the pipeline has seen of one tracked vehicle.

    Attributes:
        frames:
            Frames this vehicle was tracked in.

        helmet_frames:
            Frames labelled "helmet".

        no_helmet_frames:
            Frames labelled "no_helmet".

        confidence:
            Last positive detector confidence (reported with the violation).

        violation:
            Set once the rule is met, never cleared.

        candidates:
            Up to TOP_CANDIDATES evidence frames, best first.

    Main operations:
        - observe(): record one frame of this vehicle.
        - offer_candidate(): keep this frame if it is among the TOP_CANDIDATES
          best views.
        - update_violation(): apply the violation rule; once met it stays met.

    Lifecycle:
        Created by the Annotator the first time the tracker reports a new
        object ID, updated on every frame that vehicle appears in, and read
        once at the end of the video.
    """

    frames: int = 0
    helmet_frames: int = 0
    no_helmet_frames: int = 0
    confidence: float = 0.0  # last positive detector confidence
    violation: bool = False  # set once the rule is met, never cleared
    candidates: list[Candidate] = field(default_factory=list)  # best first

    def observe(self, label: str | None, confidence: float,
                frame_index: int = 0, bbox: tuple[int, int, int, int] | None = None) -> None:
        """
        Purpose:
            Record one frame of this vehicle.

        Inputs:
            label:
                "helmet", "no_helmet" or None (not classified yet).

            confidence:
                Detector confidence. On frames the detector skipped (the PGIE
                interval) the tracker reports -0.1; those frames are not used as
                evidence, because the box is only the tracker's prediction.

            frame_index:
                Frame number in the video.

            bbox:
                Where the vehicle is in this frame (stream pixels).

        Process:
            1. Count the frame.
            2. On a real detection (confidence > 0), keep the confidence and
               offer the frame as an evidence candidate.
            3. Count the frame as helmet or no_helmet when it has a label.

        Output:
            None.
        """
        self.frames += 1
        if confidence > 0:
            self.confidence = confidence
            if bbox is not None:
                self.offer_candidate(frame_index, bbox, confidence)
        if label == "no_helmet":
            self.no_helmet_frames += 1
        elif label == "helmet":
            self.helmet_frames += 1

    def offer_candidate(self, frame_index: int, bbox: tuple[int, int, int, int], confidence: float) -> None:
        """
        Purpose:
            Keep this frame if it is among the TOP_CANDIDATES best views.

            Score = box area x confidence: a bigger box means the vehicle is closer to
            the camera, so the rider and the plate cover more pixels. A frame within
            MIN_CANDIDATE_GAP of a kept one replaces it only if it scores higher, so the
            candidates stay different moments.

        Inputs:
            frame_index:
                Frame number in the video.

            bbox:
                x, y, width, height in stream pixels.

            confidence:
                Detector confidence (> 0).

        Process:
            1. Score the frame: box area x confidence.
            2. Ignore it if a kept candidate within MIN_CANDIDATE_GAP frames
               scores at least as high.
            3. Otherwise replace those nearby candidates with it and keep the
               best TOP_CANDIDATES.

        Output:
            None.
        """
        score = bbox[2] * bbox[3] * confidence
        new = Candidate(frame_index, tuple(bbox), score)
        near = [c for c in self.candidates if abs(c.frame_index - frame_index) < MIN_CANDIDATE_GAP]
        if any(c.score >= score for c in near):
            return
        kept = [c for c in self.candidates if c not in near] + [new]
        self.candidates = sorted(kept, key=lambda c: c.score, reverse=True)[:TOP_CANDIDATES]

    def update_violation(self) -> bool:
        """
        Purpose:
            Apply the violation rule; once met it stays met.

            The rule: tracked for at least MIN_TRACK_FRAMES, labelled "no_helmet" on at
            least MIN_NO_HELMET_FRAMES, and "no_helmet" more often than "helmet". The
            helmet label stays on a vehicle until the classifier re-runs (every 10
            frames), so the thresholds need about two separate "no_helmet" results: one
            wrong classification never fines anyone.

        Inputs:
            None.

        Process:
            1. If not already a violator, check the three conditions: enough
               frames tracked, enough no_helmet frames, and more no_helmet than
               helmet frames.
            2. Return the (sticky) result.

        Output:
            Whether this vehicle is a violator.
        """
        if not self.violation:
            self.violation = (
                self.frames >= MIN_TRACK_FRAMES
                and self.no_helmet_frames >= MIN_NO_HELMET_FRAMES
                and self.no_helmet_frames > self.helmet_frames
            )
        return self.violation
