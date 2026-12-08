import { useEffect, useState } from "react";

import { AppShell } from "../components/AppShell";
import { DataTable } from "../components/DataTable";
import { StatCard } from "../components/StatCard";
import { fetchChallans, fetchCitizenVehicles } from "../lib/api";
import { useAuth } from "../state/AuthContext";
import type { Challan, Vehicle } from "../types";

export default function CitizenDashboard() {
  const { user } = useAuth();
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [challans, setChallans] = useState<Challan[]>([]);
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
        const [vehicleResponse, challanResponse] = await Promise.all([
          fetchCitizenVehicles(user.token, user.loginId),
          fetchChallans(user.token)
        ]);
        setVehicles(vehicleResponse);
        setChallans(challanResponse);
      } catch (loadError) {
        setError(loadError instanceof Error ? loadError.message : "Unable to load citizen dashboard");
      } finally {
        setIsLoading(false);
      }
    }

    void load();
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
              { key: "owner_dl", header: "Owner DL", render: (vehicle) => vehicle.owner_dl },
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
