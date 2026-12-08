import { useEffect, useState } from "react";

import { AppShell } from "../components/AppShell";
import { DataTable } from "../components/DataTable";
import { StatCard } from "../components/StatCard";
import { fetchAllVehicles } from "../lib/api";
import { useAuth } from "../state/AuthContext";
import type { Vehicle } from "../types";

export default function StaffVehiclesPage() {
  const { user } = useAuth();
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      if (!user) {
        return;
      }

      setIsLoading(true);
      setError("");

      try {
        const vehicleResponse = await fetchAllVehicles(user.token);
        setVehicles(vehicleResponse);
      } catch (loadError) {
        setError(loadError instanceof Error ? loadError.message : "Unable to load vehicles");
      } finally {
        setIsLoading(false);
      }
    }

    void load();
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
          value={new Set(vehicles.map((vehicle) => vehicle.owner_dl)).size}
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
          description="Staff can inspect every vehicle number, linked owner DL, and the creation timestamp."
          rows={vehicles}
          emptyText="No vehicle records are available right now."
          tableWrapClassName="table-wrap-scroll-y"
          columns={[
            { key: "vehicle_id", header: "Vehicle ID", render: (vehicle) => vehicle.vehicle_id },
            { key: "vehicle_number", header: "Vehicle Number", render: (vehicle) => vehicle.vehicle_number },
            { key: "owner_dl", header: "Owner DL", render: (vehicle) => vehicle.owner_dl },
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
