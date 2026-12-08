import { FormEvent, useEffect, useState } from "react";

import { AppShell } from "../components/AppShell";
import { DataTable } from "../components/DataTable";
import { StatCard } from "../components/StatCard";
import { fetchInferenceJobs, uploadInferenceVideo } from "../lib/api";
import { useAuth } from "../state/AuthContext";
import type { InferenceJob } from "../types";

export default function VideoUploadPage() {
  const { user } = useAuth();
  const [jobs, setJobs] = useState<InferenceJob[]>([]);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [frameStride, setFrameStride] = useState(5);
  const [maxFrames, setMaxFrames] = useState("");
  const [saveOutput, setSaveOutput] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isLoadingJobs, setIsLoadingJobs] = useState(true);
  const [error, setError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  useEffect(() => {
    if (!user) {
      return;
    }

    let isCancelled = false;

    async function loadJobs() {
      try {
        const response = await fetchInferenceJobs(user.token);
        if (!isCancelled) {
          setJobs(response);
          setError("");
          setIsLoadingJobs(false);
        }
      } catch (loadError) {
        if (!isCancelled) {
          setError(loadError instanceof Error ? loadError.message : "Unable to load inference jobs");
          setIsLoadingJobs(false);
        }
      }
    }

    void loadJobs();
    const intervalId = window.setInterval(() => {
      void loadJobs();
    }, 4000);

    return () => {
      isCancelled = true;
      window.clearInterval(intervalId);
    };
  }, [user]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!user || !selectedFile) {
      return;
    }

    setIsUploading(true);
    setError("");
    setSuccessMessage("");

    try {
      const createdJob = await uploadInferenceVideo(
        user.token,
        selectedFile,
        frameStride,
        maxFrames.trim() ? Number(maxFrames) : null,
        saveOutput
      );
      setJobs((current) => [createdJob, ...current]);
      setSelectedFile(null);
      setMaxFrames("");
      setSaveOutput(false);
      setSuccessMessage(
        `Upload accepted. Job #${createdJob.job_id} is now queued${createdJob.save_output ? " with output video saving enabled" : ""}.`
      );
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : "Unable to upload video");
    } finally {
      setIsUploading(false);
    }
  }

  return (
    <AppShell
      title="Inference Uploads"
      subtitle="Submit traffic footage for asynchronous helmet-violation analysis and track each job as it runs."
    >
      {error ? <div className="error-banner">{error}</div> : null}
      {successMessage ? <div className="success-banner">{successMessage}</div> : null}

      <section className="stats-grid">
        <StatCard label="Total Jobs" value={jobs.length} tone="blue" />
        <StatCard
          label="Running"
          value={jobs.filter((job) => job.status === "running" || job.status === "queued").length}
          tone="amber"
        />
        <StatCard
          label="Completed"
          value={jobs.filter((job) => job.status === "completed").length}
          tone="green"
        />
      </section>

      <section className="panel">
        <div className="panel-header">
          <div>
            <h2>Upload Video</h2>
            <p>Submit a video file to the inference service. The backend returns a job id immediately.</p>
          </div>
        </div>

        <form className="upload-form" onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="videoFile">Video File</label>
            <input
              id="videoFile"
              type="file"
              accept="video/*"
              onChange={(event) => setSelectedFile(event.target.files?.[0] ?? null)}
              required
            />
          </div>

          <div className="upload-grid">
            <div className="field">
              <label htmlFor="frameStride">Frame Stride</label>
              <input
                id="frameStride"
                min={1}
                type="number"
                value={frameStride}
                onChange={(event) => setFrameStride(Number(event.target.value))}
                required
              />
            </div>

            <div className="field">
              <label htmlFor="maxFrames">Max Frames</label>
              <input
                id="maxFrames"
                min={1}
                type="number"
                value={maxFrames}
                onChange={(event) => setMaxFrames(event.target.value)}
                placeholder="Optional"
              />
            </div>
          </div>

          <label className="checkbox-field" htmlFor="saveOutput">
            <input
              id="saveOutput"
              type="checkbox"
              checked={saveOutput}
              onChange={(event) => setSaveOutput(event.target.checked)}
            />
            <span>Save annotated output video with track IDs, confidences, and model overlays</span>
          </label>

          <button className="primary-button upload-button" disabled={isUploading || !selectedFile} type="submit">
            {isUploading ? "Uploading..." : "Create Inference Job"}
          </button>
        </form>
      </section>

      {isLoadingJobs ? <div className="panel loading-panel">Loading jobs...</div> : null}

      {!isLoadingJobs ? (
        <DataTable<InferenceJob>
          title="Inference Jobs"
          description="Recent background inference jobs, including status, processing metrics, and output video path when available."
          rows={jobs}
          emptyText="No inference jobs have been created yet."
          tableWrapClassName="table-wrap-scroll-y"
          columns={[
            { key: "job_id", header: "Job ID", render: (job) => job.job_id },
            { key: "status", header: "Status", render: (job) => job.status },
            { key: "source", header: "Source File", render: (job) => job.source_filename },
            { key: "stride", header: "Stride", render: (job) => job.frame_stride },
            {
              key: "save_output",
              header: "Save Output",
              render: (job) => (job.save_output ? "Yes" : "No")
            },
            {
              key: "frames",
              header: "Processed Frames",
              render: (job) => job.result?.processed_frames ?? "-"
            },
            {
              key: "violations",
              header: "Violations",
              render: (job) => job.result?.violations?.length ?? 0
            },
            {
              key: "output_video",
              header: "Output Video",
              render: (job) => job.result?.output_video_path ?? "-"
            },
            {
              key: "created_at",
              header: "Created At",
              render: (job) => new Date(job.created_at).toLocaleString()
            }
          ]}
        />
      ) : null}
    </AppShell>
  );
}
