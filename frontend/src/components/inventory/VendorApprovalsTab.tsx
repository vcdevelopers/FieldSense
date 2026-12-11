import React, { useState, useEffect } from "react";
import { CheckCircle, XCircle, RefreshCw, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DataTable, Column } from "@/components/ui/DataTable";
import { GlassModal } from "@/components/ui/GlassModal";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import { useMasterData } from "@/contexts/MasterDataContext";

export function VendorApprovalsTab() {
  const { products, vendors } = useMasterData();
  const [proposals, setProposals] = useState<any[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  
  const [rejectModalOpen, setRejectModalOpen] = useState(false);
  const [rejectingId, setRejectingId] = useState<string | null>(null);
  const [rejectionReason, setRejectionReason] = useState("");

  const [requestModalOpen, setRequestModalOpen] = useState(false);
  const [requestVendorId, setRequestVendorId] = useState("");
  const [requestProductId, setRequestProductId] = useState("");

  const getHeaders = () => ({
    'Content-Type': 'application/json',
    'X-User-Id': sessionStorage.getItem("userId") || "",
    'X-User-Role': sessionStorage.getItem("userRole") || "",
    'X-Organization-Id': sessionStorage.getItem("organizationId") || "",
  });

  const fetchProposals = async () => {
    setIsLoading(true);
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/vendor-products/`, { headers: getHeaders() });
      if (res.ok) {
        const data = await res.json();
        // Only show SUBMITTED, DRAFT, or REQUESTED proposals for review
        setProposals(data.filter((p: any) => p.status === 'SUBMITTED' || p.status === 'DRAFT' || p.status === 'REQUESTED'));
      }
    } catch (e) {
      toast.error("Failed to load proposals");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchProposals();
  }, []);

  const handleAction = async (id: string, status: 'APPROVED' | 'REJECTED') => {
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/vendor-products/${id}/`, {
        method: 'PATCH',
        headers: getHeaders(),
        body: JSON.stringify({ status })
      });
      if (res.ok) {
        toast.success(`Proposal ${status.toLowerCase()} successfully`);
        fetchProposals();
      } else {
        toast.error(`Failed to update proposal status`);
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  const handleRejectSubmit = async () => {
    if (!rejectingId) return;
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/vendor-products/${rejectingId}/`, {
        method: 'PATCH',
        headers: getHeaders(),
        body: JSON.stringify({ status: 'REJECTED', rejectionReason })
      });
      if (res.ok) {
        toast.success(`Proposal rejected successfully`);
        setRejectModalOpen(false);
        setRejectingId(null);
        setRejectionReason("");
        fetchProposals();
      } else {
        toast.error(`Failed to reject proposal`);
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  const handleRequestSubmit = async () => {
    if (!requestVendorId || !requestProductId) {
      toast.error("Please select both a vendor and a product.");
      return;
    }
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/vendor-products/`, {
        method: 'POST',
        headers: getHeaders(),
        body: JSON.stringify({ 
          vendorId: requestVendorId,
          productId: requestProductId,
          status: 'REQUESTED',
          purchasePrice: 0,
          vendorSku: 'TBD',
          minimumOrderQuantity: 1,
          leadTimeDays: 0
        })
      });
      if (res.ok) {
        toast.success(`Sourcing request sent to vendor successfully!`);
        setRequestModalOpen(false);
        setRequestVendorId("");
        setRequestProductId("");
        fetchProposals();
      } else {
        toast.error(`Failed to send sourcing request`);
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  const columns: Column<any>[] = [
    { 
      header: "Vendor", 
      key: "vendorId",
      render: (val) => {
        const v = vendors.find(v => v.id === val);
        return v ? v.name : String(val);
      }
    },
    { 
      header: "Product", 
      key: "productId",
      render: (val) => {
        const p = products.find(p => p.id === val);
        return p ? `${p.name} (${p.sku})` : String(val);
      }
    },
    { header: "Vendor SKU", key: "vendorSku" },
    { header: "Proposed Price", key: "purchasePrice", render: (val) => `₹${val}` },
    { header: "MOQ", key: "minimumOrderQuantity" },
    { 
      header: "Status", 
      key: "status",
      render: (val) => (
        <span className={`px-2 py-1 rounded-full text-xs font-medium ${
          val === 'REQUESTED' ? 'bg-blue-100 text-blue-700' : 'bg-yellow-100 text-yellow-700'
        }`}>
          {val === 'REQUESTED' ? 'Waiting for Vendor' : 'Pending Approval'}
        </span>
      )
    },
    { 
      header: "Actions", 
      key: "id",
      render: (id, row) => (
        row.status === 'REQUESTED' ? (
          <span className="text-sm text-slate-400 italic">Waiting for Quote</span>
        ) : (
          <div className="flex gap-2">
            <Button size="sm" onClick={() => handleAction(id as string, 'APPROVED')} className="bg-green-600 hover:bg-green-700 text-white">
              <CheckCircle className="w-4 h-4 mr-1" /> Approve
            </Button>
            <Button size="sm" variant="destructive" onClick={() => {
              setRejectingId(id as string);
              setRejectionReason("");
              setRejectModalOpen(true);
            }}>
              <XCircle className="w-4 h-4 mr-1" /> Reject
            </Button>
          </div>
        )
      )
    }
  ];

  return (
    <div className="space-y-4">
      <div className="flex justify-between items-center bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
        <h3 className="text-lg font-semibold text-slate-800">Pending Vendor Proposals</h3>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => setRequestModalOpen(true)}>
            <Send className="w-4 h-4 mr-2" />
            Request Sourcing
          </Button>
          <Button variant="outline" size="sm" onClick={fetchProposals} disabled={isLoading}>
            <RefreshCw className={`w-4 h-4 mr-2 ${isLoading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden p-4">
        {proposals.length === 0 ? (
          <div className="text-center text-slate-500 py-8">
            No pending proposals from vendors.
          </div>
        ) : (
          <DataTable columns={columns} data={proposals} />
        )}
      </div>

      <GlassModal isOpen={rejectModalOpen} onClose={() => setRejectModalOpen(false)} title="Reject Proposal">
        <div className="space-y-4 pt-4">
          <div className="space-y-2">
            <Label>Reason for Rejection / Counter-Offer</Label>
            <Input 
              value={rejectionReason} 
              onChange={(e) => setRejectionReason(e.target.value)} 
              placeholder="e.g. Price too high, please reduce to ₹180" 
            />
          </div>
          <div className="flex justify-end gap-3 pt-4">
            <Button variant="outline" onClick={() => setRejectModalOpen(false)}>Cancel</Button>
            <Button variant="destructive" onClick={handleRejectSubmit}>Confirm Reject</Button>
          </div>
        </div>
      </GlassModal>

      <GlassModal isOpen={requestModalOpen} onClose={() => setRequestModalOpen(false)} title="Request Sourcing from Vendor">
        <div className="space-y-4 pt-4">
          <div className="space-y-2">
            <Label>Select Vendor</Label>
            <Select value={requestVendorId} onValueChange={setRequestVendorId}>
              <SelectTrigger><SelectValue placeholder="Select Vendor" /></SelectTrigger>
              <SelectContent>
                {vendors.map(v => <SelectItem key={v.id} value={v.id}>{v.name}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label>Select Master Product</Label>
            <Select value={requestProductId} onValueChange={setRequestProductId}>
              <SelectTrigger><SelectValue placeholder="Select Product" /></SelectTrigger>
              <SelectContent>
                {products.map(p => <SelectItem key={p.id} value={p.id}>{p.name} ({p.sku})</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="flex justify-end gap-3 pt-4">
            <Button variant="outline" onClick={() => setRequestModalOpen(false)}>Cancel</Button>
            <Button onClick={handleRequestSubmit}>Send Request</Button>
          </div>
        </div>
      </GlassModal>
    </div>
  );
}
