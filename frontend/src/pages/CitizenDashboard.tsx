/**
 * MODULE: CitizenDashboard.tsx
 *
 * Purpose:
 *     Citizen home page.
 *
 * Responsibilities:
 *     - Load and show the citizen's vehicles and the challans issued to them
 *       (CitizenDashboard).
 */

import { useEffect, useState } from "react";

import { AppShell } from "../components/AppShell";
import { DataTable } from "../components/DataTable";
import { StatCard } from "../components/StatCard";
import { fetchChallans, fetchCitizenVehicles } from "../lib/api";
import { useAuth } from "../state/AuthContext";
import type { Challan, Vehicle } from "../types";

/**
 * Purpose:
 *     A citizen's vehicles and the challans issued to them.
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. Read the signed-in user.
 *     2. When the user is known, load vehicles and challans in parallel (load).
 *     3. Show counts, the vehicle table and the challan table, or the loading
 *        or error state.
 *
 * Output:
 *     The page element.
 *
 * Why:
 *     Both lists come from the server already limited to this citizen: the
 *     vehicle service refuses other citizens' IDs, and the challan service
 *     returns only challans on the citizen's own vehicles.
 */
export default function CitizenDashboard() {
  const { user } = useAuth();
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [challans, setChallans] = useState<Challan[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    /**
     * Purpose:
     *     Load the citizen's vehicles and challans into the page's state.
     *
     * Inputs:
     *     None.
     *
     * Process:
     *     1. Stop if nobody is signed in.
     *     2. Show the loading state and clear any old error.
     *     3. Fetch the vehicles (by the user's ID) and the challans in parallel
     *        and store both.
     *     4. Show the error message if a request fails ("Unable to load citizen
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
        const [vehicleResponse, challanResponse] = await Promise.all([
          fetchCitizenVehicles(user.userId),
          fetchChallans()
        ]);
        setVehicles(vehicleResponse);
        setChallans(challanResponse);
      } catch (loadError) {
        setError(loadError instanceof Error ? loadError.message : "Unable to load citizen dashboard");
      } finally {
        setIsLoading(false);
      }
    }

    void load(); // effects can't be async, so the promise is started and ignored
  }, [user]);

  return (
    <AppShell
      title="Citizen Portal"
      subtitle="Review vehicles registered to your license and stay on top of issued challans."
    >
      {error ? <div className="error-banner">{error}</div> : null}

      <section className="stats-grid">
        <StatCard label="Registered Vehicles" value={vehicles.length} tone="blue" />
        <StatCard label="Issued Challans" value={challans.length} tone="amber" />
        <StatCard
          label="Total Fine"
          value={`Rs. ${challans.reduce((sum, challan) => sum + challan.fine_amount, 0).toFixed(2)}`}
          tone="red"
        />
      </section>

      {isLoading ? <div className="panel loading-panel">Loading dashboard...</div> : null}

      {!isLoading ? (
        <>
          <DataTable<Vehicle>
            title="My Vehicles"
            description="Vehicle records linked to your driving license."
            rows={vehicles}
            emptyText="No vehicles were found for this citizen."
            columns={[
              { key: "vehicle_number", header: "Vehicle Number", render: (vehicle) => vehicle.vehicle_number },
              { key: "owner_citizen_id", header: "Owner (citizen ID)", render: (vehicle) => vehicle.owner_citizen_id },
              {
                key: "created_at",
                header: "Created At",
                render: (vehicle) => new Date(vehicle.created_at).toLocaleString()
              }
            ]}
          />

          <DataTable<Challan>
            title="My Challans"
            description="Only challans associated with vehicles tied to your driving license are shown here."
            rows={challans}
            emptyText="No challans are associated with your vehicles."
            columns={[
              { key: "challan_id", header: "Challan ID", render: (challan) => challan.challan_id },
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
