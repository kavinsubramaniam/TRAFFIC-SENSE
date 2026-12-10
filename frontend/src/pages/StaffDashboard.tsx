/**
 * MODULE: StaffDashboard.tsx
 *
 * Purpose:
 *     Staff home page: the violation review queue and the challan ledger.
 *
 * Responsibilities:
 *     - Load violations and challans (load).
 *     - Let the verifier type the plate and confirm or reject each pending
 *       violation (handleStatusUpdate).
 *     - Show confirmed and rejected violations and the issued challans.
 */

import { useEffect, useMemo, useState } from "react";

import { AppShell } from "../components/AppShell";
import { DataTable } from "../components/DataTable";
import { StatCard } from "../components/StatCard";
import { buildEvidenceUrl, fetchChallans, fetchViolations, updateViolationStatus } from "../lib/api";
import { useAuth } from "../state/AuthContext";
import type { Challan, Violation } from "../types";

/**
 * Purpose:
 *     The verifier's workspace: review pending violations and see the outcomes.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. When the user is known, load violations and challans (load).
 *     2. Split the violations by status (recomputed only when they change).
 *     3. Show counts, the pending queue with evidence links, plate inputs and
 *        Confirm/Reject buttons, and the outcome tables.
 *
 * Output:
 *     The page element.
 *
 * Why:
 *     Human in the loop: the pipeline does not read number plates. The verifier
 *     opens the evidence image, types the plate, and confirms; the server
 *     checks the plate is a registered vehicle and issues the challan.
 */
export default function StaffDashboard() {
  const { user } = useAuth();
  const [violations, setViolations] = useState<Violation[]>([]);
  const [challans, setChallans] = useState<Challan[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  // The violation whose decision is being sent (its buttons are disabled).
  const [updatingId, setUpdatingId] = useState<number | null>(null);
  // Plate numbers typed by the verifier, per pending violation (human in the loop).
  const [plates, setPlates] = useState<Record<number, string>>({});

  useEffect(() => {
    /**
     * Purpose:
     *     Load violations and challans into the page's state.
     *
     * Inputs:
     *     None.
     *
     * Process:
     *     1. Stop if nobody is signed in.
     *     2. Show the loading state and clear any old error.
     *     3. Fetch violations and challans in parallel and store both.
     *     4. Show the error message if a request fails ("Unable to load staff
     *        dashboard").
     *     5. Clear the loading state either way.
     *
     * Output:
     *     Nothing; the results go into React state.
     */
    async function load() {
      if (!user) {
        return;
      }

      setIsLoading(true);
      setError("");

      try {
        const [violationsResponse, challansResponse] = await Promise.all([
          fetchViolations(),
          fetchChallans()
        ]);
        setViolations(violationsResponse);
        setChallans(challansResponse);
      } catch (loadError) {
        setError(loadError instanceof Error ? loadError.message : "Unable to load staff dashboard");
      } finally {
        setIsLoading(false);
      }
    }

    void load(); // effects can't be async, so the promise is started and ignored
  }, [user]);

  // Derived lists, recomputed only when the violations change.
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

  /**
   * Purpose:
   *     Send a decision for one violation, then refresh the challans.
   *
   * Inputs:
   *     violationId:
   *         The violation being reviewed.
   *     newStatus:
   *         "confirmed" (sends the typed plate) or "rejected".
   *
   * Process:
   *     1. Disable that violation's buttons and clear the error.
   *     2. Send the decision, with the trimmed plate when confirming.
   *     3. Replace the violation in the list with the server's updated copy.
   *     4. Reload the challans (confirming may have issued one) and forget the
   *        typed plate.
   *     5. Show the server's error on failure (e.g. unregistered plate); re-
   *        enable the buttons.
   *
   * Output:
   *     Nothing.
   */
  async function handleStatusUpdate(violationId: number, newStatus: string) {
    if (!user) {
      return;
    }

    setUpdatingId(violationId);
    setError("");

    try {
      const plate = newStatus === "confirmed" ? plates[violationId]?.trim() : undefined;
      const updatedViolation = await updateViolationStatus(violationId, newStatus, plate);
      setViolations((current) =>
        current.map((violation) =>
          violation.violation_id === updatedViolation.violation_id ? updatedViolation : violation
        )
      );

      // Confirming may have issued a challan, so reload the ledger.
      const refreshedChallans = await fetchChallans();
      setChallans(refreshedChallans);
      // Drop the typed plate for this violation; it has left the queue.
      setPlates(({ [violationId]: _done, ...rest }) => rest);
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
            description="Open the evidence, type the number plate you can read, then confirm. Reject if there is no violation or the plate is unreadable."
            rows={pendingViolations}
            emptyText="No pending violations are available right now."
            tableWrapClassName="table-wrap-scroll-y"
            columns={[
              { key: "violation_id", header: "Violation ID", render: (violation) => violation.violation_id },
              { key: "type", header: "Type", render: (violation) => violation.violation_type },
              { key: "source", header: "Source", render: (violation) => violation.source },
              {
                key: "confidence",
                header: "Confidence",
                render: (violation) => `${(violation.confidence_score * 100).toFixed(1)}%`
              },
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
                key: "plate",
                header: "Number Plate",
                render: (violation) => (
                  <input
                    aria-label={`Number plate for violation ${violation.violation_id}`}
                    className="plate-input"
                    placeholder="e.g. TN01AB1234"
                    value={plates[violation.violation_id] ?? ""}
                    onChange={(event) =>
                      setPlates((current) => ({ ...current, [violation.violation_id]: event.target.value }))
                    }
                  />
                )
              },
              {
                key: "actions",
                header: "Actions",
                render: (violation) => (
                  <div className="row-actions">
                    <button
                      disabled={updatingId === violation.violation_id || !plates[violation.violation_id]?.trim()}
                      title="Enter the number plate first"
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
              { key: "vehicle_number", header: "Vehicle Number", render: (violation) => violation.vehicle_number ?? "—" },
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
              { key: "vehicle_number", header: "Vehicle Number", render: (violation) => violation.vehicle_number ?? "—" },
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
