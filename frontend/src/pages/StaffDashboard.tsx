import { useEffect, useMemo, useState } from "react";

import { AppShell } from "../components/AppShell";
import { DataTable } from "../components/DataTable";
import { StatCard } from "../components/StatCard";
import { buildEvidenceUrl, fetchChallans, fetchViolations, updateViolationStatus } from "../lib/api";
import { useAuth } from "../state/AuthContext";
import type { Challan, Violation } from "../types";

export default function StaffDashboard() {
  const { user } = useAuth();
  const [violations, setViolations] = useState<Violation[]>([]);
  const [challans, setChallans] = useState<Challan[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [updatingId, setUpdatingId] = useState<number | null>(null);

  useEffect(() => {
    async function load() {
      if (!user) {
        return;
      }

      setIsLoading(true);
      setError("");

      try {
        const [violationsResponse, challansResponse] = await Promise.all([
          fetchViolations(user.token),
          fetchChallans(user.token)
        ]);
        setViolations(violationsResponse);
        setChallans(challansResponse);
      } catch (loadError) {
        setError(loadError instanceof Error ? loadError.message : "Unable to load staff dashboard");
      } finally {
        setIsLoading(false);
      }
    }

    void load();
  }, [user]);

  const confirmedCount = useMemo(
    () => violations.filter((violation) => violation.status === "confirmed").length,
    [violations]
  );

  const rejectedCount = useMemo(
    () => violations.filter((violation) => violation.status === "rejected").length,
    [violations]
  );

  const pendingViolations = useMemo(
    () => violations.filter((violation) => violation.status === "pending"),
    [violations]
  );

  const confirmedViolations = useMemo(
    () => violations.filter((violation) => violation.status === "confirmed"),
    [violations]
  );

  const rejectedViolations = useMemo(
    () => violations.filter((violation) => violation.status === "rejected"),
    [violations]
  );

  async function handleStatusUpdate(violationId: number, newStatus: string) {
    if (!user) {
      return;
    }

    setUpdatingId(violationId);
    setError("");

    try {
      const updatedViolation = await updateViolationStatus(user.token, violationId, newStatus);
      setViolations((current) =>
        current.map((violation) =>
          violation.violation_id === updatedViolation.violation_id ? updatedViolation : violation
        )
      );

      const refreshedChallans = await fetchChallans(user.token);
      setChallans(refreshedChallans);
    } catch (updateError) {
      setError(updateError instanceof Error ? updateError.message : "Unable to update violation status");
    } finally {
      setUpdatingId(null);
    }
  }

  return (
    <AppShell
      title="Staff Console"
      subtitle="Review incoming helmet violations, confirm status changes, and inspect challan outcomes."
    >
      {error ? <div className="error-banner">{error}</div> : null}

      <section className="stats-grid">
        <StatCard label="Violations" value={violations.length} tone="red" />
        <StatCard label="Confirmed" value={confirmedCount} tone="green" />
        <StatCard label="Rejected" value={rejectedCount} tone="blue" />
        <StatCard label="Challans" value={challans.length} tone="amber" />
      </section>

      {isLoading ? <div className="panel loading-panel">Loading staff dashboard...</div> : null}

      {!isLoading ? (
        <>
          <DataTable<Violation>
            title="Violation Review Queue"
            description="Only pending violations appear here. Confirmed and rejected items move to their own sections."
            rows={pendingViolations}
            emptyText="No pending violations are available right now."
            tableWrapClassName="table-wrap-scroll-y"
            columns={[
              { key: "violation_id", header: "Violation ID", render: (violation) => violation.violation_id },
              { key: "vehicle_number", header: "Vehicle Number", render: (violation) => violation.vehicle_number },
              { key: "type", header: "Type", render: (violation) => violation.violation_type },
              { key: "source", header: "Source", render: (violation) => violation.source },
              {
                key: "confidence",
                header: "Confidence",
                render: (violation) => `${(violation.confidence_score * 100).toFixed(1)}%`
              },
              { key: "status", header: "Status", render: (violation) => violation.status },
              {
                key: "evidence",
                header: "Evidence",
                render: (violation) => (
                  <a className="table-link" href={buildEvidenceUrl(violation.evidence_url)} target="_blank" rel="noreferrer">
                    Open
                  </a>
                )
              },
              {
                key: "actions",
                header: "Actions",
                render: (violation) => (
                  <div className="row-actions">
                    <button
                      disabled={updatingId === violation.violation_id}
                      onClick={() => void handleStatusUpdate(violation.violation_id, "confirmed")}
                      type="button"
                    >
                      Confirm
                    </button>
                    <button
                      className="ghost-button"
                      disabled={updatingId === violation.violation_id}
                      onClick={() => void handleStatusUpdate(violation.violation_id, "rejected")}
                      type="button"
                    >
                      Reject
                    </button>
                  </div>
                )
              }
            ]}
          />

          <DataTable<Violation>
            title="Confirmed Violations"
            description="Violations that were reviewed and confirmed."
            rows={confirmedViolations}
            emptyText="No confirmed violations yet."
            tableWrapClassName="table-wrap-scroll-y"
            columns={[
              { key: "violation_id", header: "Violation ID", render: (violation) => violation.violation_id },
              { key: "vehicle_number", header: "Vehicle Number", render: (violation) => violation.vehicle_number },
              { key: "type", header: "Type", render: (violation) => violation.violation_type },
              { key: "source", header: "Source", render: (violation) => violation.source },
              {
                key: "confidence",
                header: "Confidence",
                render: (violation) => `${(violation.confidence_score * 100).toFixed(1)}%`
              },
              { key: "status", header: "Status", render: (violation) => violation.status },
              {
                key: "evidence",
                header: "Evidence",
                render: (violation) => (
                  <a className="table-link" href={buildEvidenceUrl(violation.evidence_url)} target="_blank" rel="noreferrer">
                    Open
                  </a>
                )
              }
            ]}
          />

          <DataTable<Violation>
            title="Rejected Violations"
            description="Violations that were reviewed and rejected."
            rows={rejectedViolations}
            emptyText="No rejected violations yet."
            tableWrapClassName="table-wrap-scroll-y"
            columns={[
              { key: "violation_id", header: "Violation ID", render: (violation) => violation.violation_id },
              { key: "vehicle_number", header: "Vehicle Number", render: (violation) => violation.vehicle_number },
              { key: "type", header: "Type", render: (violation) => violation.violation_type },
              { key: "source", header: "Source", render: (violation) => violation.source },
              {
                key: "confidence",
                header: "Confidence",
                render: (violation) => `${(violation.confidence_score * 100).toFixed(1)}%`
              },
              { key: "status", header: "Status", render: (violation) => violation.status },
              {
                key: "evidence",
                header: "Evidence",
                render: (violation) => (
                  <a className="table-link" href={buildEvidenceUrl(violation.evidence_url)} target="_blank" rel="noreferrer">
                    Open
                  </a>
                )
              }
            ]}
          />

          <DataTable<Challan>
            title="Challan Ledger"
            description="The current backend exposes all challans, but not the specific approving staff member."
            rows={challans}
            emptyText="No challans have been issued yet."
            columns={[
              { key: "challan_id", header: "Challan ID", render: (challan) => challan.challan_id },
              { key: "violation_id", header: "Violation ID", render: (challan) => challan.violation_id },
              { key: "vehicle_number", header: "Vehicle Number", render: (challan) => challan.vehicle_number },
              { key: "fine_amount", header: "Fine Amount", render: (challan) => `Rs. ${challan.fine_amount}` },
              {
                key: "issued_at",
                header: "Issued At",
                render: (challan) => new Date(challan.issued_at).toLocaleString()
              }
            ]}
          />
        </>
      ) : null}
    </AppShell>
  );
}
