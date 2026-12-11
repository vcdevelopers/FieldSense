import React, { useState, useMemo } from "react";
import { Users, Plus, Edit, Trash2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DataTable, Column } from "@/components/ui/DataTable";
import { GlassModal } from "@/components/ui/GlassModal";
import { toast } from "sonner";
import { useMasterData, Vendor } from "@/contexts/MasterDataContext";

export function VendorsTab() {
  const { vendors, setVendors } = useMasterData();
  const [searchQuery, setSearchQuery] = useState("");
  const [showModal, setShowModal] = useState(false);
  const [modalMode, setModalMode] = useState<"add" | "edit">("add");
  const [selectedVendor, setSelectedVendor] = useState<Vendor | null>(null);
  const [vendorPassword, setVendorPassword] = useState("");
  
  // Form state
  const [formData, setFormData] = useState<Partial<Vendor>>({});
  
  // Auth state
  const isGlobalAdmin = sessionStorage.getItem("isGlobalAdmin") === "true";
  const userRole = sessionStorage.getItem("userRole");
  const isAdmin = isGlobalAdmin || userRole?.toUpperCase() === "ADMIN";

  const getHeaders = () => ({
    'Content-Type': 'application/json',
    'X-User-Id': sessionStorage.getItem("userId") || "",
    'X-User-Role': sessionStorage.getItem("userRole") || "",
    'X-Organization-Id': sessionStorage.getItem("organizationId") || "",
  });

  const filteredVendors = useMemo(() => {
    return vendors.filter(v => 
      v.name.toLowerCase().includes(searchQuery.toLowerCase()) || 
      (v.contactPerson && v.contactPerson.toLowerCase().includes(searchQuery.toLowerCase())) ||
      (v.email && v.email.toLowerCase().includes(searchQuery.toLowerCase()))
    );
  }, [vendors, searchQuery]);

  const columns: Column<Vendor>[] = [
    { header: "Vendor Name", key: "name" },
    { header: "Contact Person", key: "contactPerson" },
    { header: "Mobile", key: "phone" },
    { header: "Email", key: "email" },
    { header: "GST Number", key: "gstId" },
    {
      header: "Status",
      key: "status",
      render: (_, row) => (
        <span className={`px-2 py-1 rounded-full text-xs font-medium ${row.status === 'Active' ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}`}>
          {row.status || 'Active'}
        </span>
      )
    }
  ];

  if (isAdmin) {
    columns.push({
      header: "Actions",
      key: "id",
      render: (_, row) => (
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={() => handleEdit(row)}>
            <Edit className="w-4 h-4 text-blue-600" />
          </Button>
          <Button variant="ghost" size="sm" onClick={() => handleDelete(row.id)}>
            <Trash2 className="w-4 h-4 text-red-600" />
          </Button>
        </div>
      )
    });
  }

  const handleAdd = () => {
    setModalMode("add");
    setFormData({ status: "Active", type: "Distributor" });
    setVendorPassword("");
    setShowModal(true);
  };

  const handleEdit = (vendor: Vendor) => {
    setModalMode("edit");
    setSelectedVendor(vendor);
    setFormData(vendor);
    setVendorPassword("");
    setShowModal(true);
  };

  const handleDelete = async (id: string) => {
    if (!confirm("Are you sure you want to delete this vendor?")) return;
    
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/vendors/${id}/`, {
        method: 'DELETE',
        headers: getHeaders(),
      });
      if (res.ok) {
        setVendors(vendors.filter(v => v.id !== id));
        toast.success("Vendor deleted successfully");
      } else {
        toast.error("Failed to delete vendor");
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  const handleSave = async () => {
    if (!formData.name) {
      toast.error("Vendor Name is required");
      return;
    }
    if (modalMode === "add" && vendorPassword.length < 8) {
      toast.error("Vendor password must be at least eight characters");
      return;
    }

    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const isEdit = modalMode === "edit";
      const url = isEdit ? `${BASE_INV}/vendors/${selectedVendor?.id}/` : `${BASE_INV}/vendors/`;
      
      const payload = { ...formData, ...(vendorPassword ? { password: vendorPassword } : {}) };
      if (!payload.type) payload.type = "Distributor";

      const res = await fetch(url, {
        method: isEdit ? 'PUT' : 'POST',
        headers: getHeaders(),
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        const saved = await res.json();
        if (isEdit) {
          setVendors(vendors.map(v => v.id === saved.id ? saved : v));
          toast.success("Vendor updated successfully");
        } else {
          setVendors([...vendors, saved]);
          toast.success("Vendor created successfully");
        }
        setVendorPassword("");
        setShowModal(false);
      } else {
        const err = await res.json();
        toast.error(err.detail || err.password?.[0] || err.email?.[0] || "Failed to save vendor");
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex justify-between items-center bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
        <div className="relative w-64">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
          <Input 
            placeholder="Search vendors..." 
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="pl-9 bg-slate-50"
          />
        </div>
        {isAdmin && (
          <Button onClick={handleAdd} className="bg-blue-600 hover:bg-blue-700">
            <Plus className="w-4 h-4 mr-2" />
            Add Vendor
          </Button>
        )}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <DataTable columns={columns} data={filteredVendors} />
      </div>

      <GlassModal 
        isOpen={showModal} 
        onClose={() => setShowModal(false)} 
        title={modalMode === "add" ? "Add New Vendor" : "Edit Vendor"}
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-2 col-span-2">
              <Label htmlFor="vendor-password">
                {modalMode === "add" ? "Vendor password *" : "New vendor password"}
              </Label>
              <Input
                id="vendor-password"
                type="password"
                autoComplete="new-password"
                value={vendorPassword}
                onChange={(event) => setVendorPassword(event.target.value)}
              />
            </div>
            <div className="space-y-2 col-span-2">
              <Label>Vendor Name *</Label>
              <Input 
                value={formData.name || ""} 
                onChange={(e) => setFormData({...formData, name: e.target.value})} 
                placeholder="Enter vendor name"
              />
            </div>
            <div className="space-y-2">
              <Label>Contact Person</Label>
              <Input 
                value={formData.contactPerson || ""} 
                onChange={(e) => setFormData({...formData, contactPerson: e.target.value})} 
                placeholder="Name"
              />
            </div>
            <div className="space-y-2">
              <Label>Mobile Number</Label>
              <Input 
                value={formData.phone || ""} 
                onChange={(e) => setFormData({...formData, phone: e.target.value})} 
                placeholder="Mobile number"
              />
            </div>
            <div className="space-y-2">
              <Label>Email</Label>
              <Input 
                type="email"
                value={formData.email || ""} 
                onChange={(e) => setFormData({...formData, email: e.target.value})} 
                placeholder="Email address"
              />
            </div>
            <div className="space-y-2">
              <Label>GST Number</Label>
              <Input 
                value={formData.gstId || ""} 
                onChange={(e) => setFormData({...formData, gstId: e.target.value})} 
                placeholder="GSTIN"
              />
            </div>
            <div className="space-y-2 col-span-2">
              <Label>Complete Address</Label>
              <Input 
                value={formData.address || ""} 
                onChange={(e) => setFormData({...formData, address: e.target.value})} 
                placeholder="Enter address"
              />
            </div>
            <div className="space-y-2">
              <Label>Status</Label>
              <Select value={formData.status || "Active"} onValueChange={(val: any) => setFormData({...formData, status: val})}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="Active">Active</SelectItem>
                  <SelectItem value="Inactive">Inactive</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
            <Button variant="outline" onClick={() => setShowModal(false)}>Cancel</Button>
            <Button onClick={handleSave} className="bg-blue-600 hover:bg-blue-700">Save Vendor</Button>
          </div>
        </div>
      </GlassModal>
    </div>
  );
}
