import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, ApiClientError } from "../services/apiClient";
import { useAuth } from "../stores/authStore";
import { EmptyState, SectionCard, StatusBadge } from "../components/ui/Primitives";

interface AssetItem {
  id: string;
  asset_tag: string;
  asset_name: string;
  asset_category: string;
  condition_status: string;
  purchase_cost: number;
}

interface ContractItem {
  id: string;
  contract_code: string;
  contract_type: string;
  end_date: string;
  annual_value: number;
  status: string;
}

export function AssetsAndSupplyPage() {
  const { accessToken } = useAuth();
  const queryClient = useQueryClient();

  const [assetTag, setAssetTag] = useState("");
  const [assetName, setAssetName] = useState("");
  const [serialNumber, setSerialNumber] = useState("");
  const [branchId, setBranchId] = useState("");
  const [purchaseCost, setPurchaseCost] = useState("150000");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const assetsQuery = useQuery({
    queryKey: ["hospital-assets"],
    queryFn: () => apiRequest<AssetItem[]>("/assets-procurement/assets", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const contractsQuery = useQuery({
    queryKey: ["expiring-contracts"],
    queryFn: () => apiRequest<ContractItem[]>("/assets-procurement/contracts/expiring?within_days=60", { token: accessToken }),
    enabled: Boolean(accessToken),
  });

  const registerAssetMutation = useMutation({
    mutationFn: () =>
      apiRequest<AssetItem>("/assets-procurement/assets", {
        method: "POST",
        token: accessToken,
        body: JSON.stringify({
          asset_tag: assetTag,
          asset_name: assetName,
          asset_category: "biomedical",
          branch_id: branchId,
          serial_number: serialNumber,
          purchase_cost: Number(purchaseCost),
        }),
      }),
    onSuccess: (res) => {
      setStatusMsg(`Registered asset ${res.asset_tag} (${res.asset_name}).`);
      setAssetTag("");
      setAssetName("");
      setSerialNumber("");
      queryClient.invalidateQueries({ queryKey: ["hospital-assets"] });
    },
    onError: (err) => setStatusMsg(err instanceof ApiClientError ? err.message : "Failed to register hospital asset."),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Hospital Assets, Maintenance & Contracts</h1>
        <p className="text-xs text-slate-500">
          Biomedical equipment lifecycle, preventive calibration status, vendor procurement, and AMC expiry alerts
        </p>
      </div>

      {statusMsg && (
        <div role="status" className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
          {statusMsg}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Hospital Biomedical & Facility Asset Register">
          {assetsQuery.data && assetsQuery.data.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Tag</th>
                    <th className="py-2 pr-3">Asset</th>
                    <th className="py-2 pr-3">Category</th>
                    <th className="py-2">Condition</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {assetsQuery.data.map((a) => (
                    <tr key={a.id}>
                      <td className="py-2 pr-3 font-mono text-slate-700">{a.asset_tag}</td>
                      <td className="py-2 pr-3 text-slate-800">{a.asset_name}</td>
                      <td className="py-2 pr-3 text-slate-600">{a.asset_category}</td>
                      <td className="py-2">
                        <StatusBadge variant={a.condition_status === "operational" ? "success" : "danger"}>
                          {a.condition_status}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              title="No registered assets"
              description="Register biomedical ventilators, imaging scanners, and facility equipment below."
            />
          )}

          <div className="mt-4 border-t border-slate-100 pt-4 space-y-2.5">
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label htmlFor="asset-tag" className="block text-xs font-medium text-slate-700">
                  Asset Tag
                </label>
                <input
                  id="asset-tag"
                  value={assetTag}
                  onChange={(e) => setAssetTag(e.target.value)}
                  placeholder="BIO-MRI-01"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="asset-name" className="block text-xs font-medium text-slate-700">
                  Asset Name
                </label>
                <input
                  id="asset-name"
                  value={assetName}
                  onChange={(e) => setAssetName(e.target.value)}
                  placeholder="3T MRI Scanner"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
            </div>
            <div className="grid grid-cols-3 gap-2.5">
              <div>
                <label htmlFor="asset-serial" className="block text-xs font-medium text-slate-700">
                  Serial Number
                </label>
                <input
                  id="asset-serial"
                  value={serialNumber}
                  onChange={(e) => setSerialNumber(e.target.value)}
                  placeholder="SN-10092"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="asset-branch" className="block text-xs font-medium text-slate-700">
                  Branch ID
                </label>
                <input
                  id="asset-branch"
                  value={branchId}
                  onChange={(e) => setBranchId(e.target.value)}
                  placeholder="Branch UUID"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="asset-cost" className="block text-xs font-medium text-slate-700">
                  Purchase Cost (₹)
                </label>
                <input
                  id="asset-cost"
                  type="number"
                  value={purchaseCost}
                  onChange={(e) => setPurchaseCost(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
            </div>
            <button
              type="button"
              disabled={!assetTag || !assetName || !serialNumber || !branchId || registerAssetMutation.isPending}
              onClick={() => registerAssetMutation.mutate()}
              className="rounded-md bg-sky-700 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-sky-800 disabled:opacity-60"
            >
              Register Hospital Asset
            </button>
          </div>
        </SectionCard>

        <SectionCard title="Contracts Nearing Renewal (Next 60 Days)" subtitle="Vendor AMC, payer, and medical supply contract alerts">
          {contractsQuery.data && contractsQuery.data.length > 0 ? (
            <div className="space-y-2.5">
              {contractsQuery.data.map((c) => (
                <div key={c.id} className="flex items-center justify-between rounded border border-slate-200 px-3 py-2 text-xs">
                  <div>
                    <div className="font-medium text-slate-800">
                      {c.contract_code} ({c.contract_type.toUpperCase()})
                    </div>
                    <div className="text-slate-500">
                      Expires {c.end_date} • Annual ₹{c.annual_value.toLocaleString()}
                    </div>
                  </div>
                  <StatusBadge variant="warning">{c.status}</StatusBadge>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No contracts expiring within 60 days"
              description="Upcoming biomedical AMC and supply agreements appear automatically."
            />
          )}
        </SectionCard>
      </div>
    </div>
  );
}
