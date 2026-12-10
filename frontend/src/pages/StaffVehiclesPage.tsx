/**
 * MODULE: StaffVehiclesPage.tsx
 *
 * Purpose:
 *     Staff page: the vehicle register.
 *
 * Responsibilities:
 *     - Load and show every registered vehicle and its owner
 *       (StaffVehiclesPage).
 */

import { useEffect, useState } from "react";

import { AppShell } from "../components/AppShell";
import { DataTable } from "../components/DataTable";
import { StatCard } from "../components/StatCard";
import { fetchAllVehicles } from "../lib/api";
import { useAuth } from "../state/AuthContext";
import type { Vehicle } from "../types";

/**
 * Purpose:
 *     Every registered vehicle and its owner's citizen ID (staff only).
 *
 * Inputs:
 *     None.
 *
 * Process:
 *     1. When the user is known, load all vehicles (load).
 *     2. Show the count and the vehicle table, or the loading or error state.
 *
 * Output:
 *     The page element.
 */
export default function StaffVehiclesPage() {
  const { user } = useAuth();
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    /**
     * Purpose:
     *     Load every registered vehicle into the page's state.
     *
     * Inputs:
     *     None.
     *
     * Process:
     *     1. Stop if nobody is signed in.
     *     2. Show the loading state and clear any old error.
     *     3. Fetch all vehicles and store them.
     *     4. Show the error message if a request fails ("Unable to load
     *        vehicles").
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
        const vehicleResponse = await fetchAllVehicles();
        setVehicles(vehicleResponse);
      } catch (loadError) {
        setError(loadError instanceof Error ? loadError.message : "Unable to load vehicles");
      } finally {
        setIsLoading(false);
      }
    }

    void load(); // effects can't be async, so the promise is started and ignored
  }, [user]);

  return (
    <AppShell
      title="Vehicle Records"
      subtitle="Browse every registered vehicle record available to staff across the system."
    >
      {error ? <div className="error-banner">{error}</div> : null}

      <section className="stats-grid">
        <StatCard label="Total Vehicles" value={vehicles.length} tone="blue" />
        <StatCard
          label="Unique Owners"
          value={new Set(vehicles.map((vehicle) => vehicle.owner_citizen_id)).size}
          tone="green"
        />
        <StatCard
          label="Latest Record"
          value={
            vehicles.length
              ? new Date(
                  vehicles.reduce((latest, vehicle) =>
                    new Date(vehicle.created_at) > new Date(latest.created_at) ? vehicle : latest
                  ).created_at
                ).toLocaleDateString()
              : "-"
          }
          tone="amber"
        />
      </section>

      {isLoading ? <div className="panel loading-panel">Loading vehicle records...</div> : null}

      {!isLoading ? (
        <DataTable<Vehicle>
          title="All Vehicles"
          description="Staff can inspect every vehicle number, owning citizen ID, and the creation timestamp."
          rows={vehicles}
          emptyText="No vehicle records are available right now."
          tableWrapClassName="table-wrap-scroll-y"
          columns={[
            { key: "vehicle_id", header: "Vehicle ID", render: (vehicle) => vehicle.vehicle_id },
            { key: "vehicle_number", header: "Vehicle Number", render: (vehicle) => vehicle.vehicle_number },
            { key: "owner_citizen_id", header: "Owner (citizen ID)", render: (vehicle) => vehicle.owner_citizen_id },
            {
              key: "created_at",
              header: "Created At",
              render: (vehicle) => new Date(vehicle.created_at).toLocaleString()
            }
          ]}
        />
      ) : null}
    </AppShell>
  );
}
