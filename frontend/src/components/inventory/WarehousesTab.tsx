import React, { useState, useMemo, useEffect } from "react";
import { Warehouse, Plus, Edit, Trash2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DataTable, Column } from "@/components/ui/DataTable";
import { GlassModal } from "@/components/ui/GlassModal";
import { toast } from "sonner";
import { useMasterData, Location } from "@/contexts/MasterDataContext";

export function WarehousesTab() {
  const { locations, setLocations } = useMasterData();
  const [searchQuery, setSearchQuery] = useState("");
  const [showModal, setShowModal] = useState(false);
  const [modalMode, setModalMode] = useState<"add" | "edit">("add");
  const [selectedLocation, setSelectedLocation] = useState<Location | null>(null);
  
  // Stock data for calculations
  const [stockLevels, setStockLevels] = useState<any[]>([]);
  
  // Form state
  const [formData, setFormData] = useState<Partial<Location>>({});
  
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

  useEffect(() => {
    // Fetch live stock levels to calculate warehouse utilization
    const fetchStockLevels = async () => {
      try {
        const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
        const res = await fetch(`${BASE_INV}/stock-levels/`, { headers: getHeaders() });
        if (res.ok) {
          const data = await res.json();
          setStockLevels(Array.isArray(data) ? data : []);
        }
      } catch (e) {
        console.error("Failed to fetch stock levels", e);
      }
    };
    fetchStockLevels();
  }, []);

  const getWarehouseStock = (locationId: string) => {
    return stockLevels
      .filter(s => s.location === locationId || (s.location && s.location.id === locationId))
      .reduce((acc, curr) => acc + (curr.quantityAvailable || 0), 0);
  };

  const filteredWarehouses = useMemo(() => {
    return locations
      .filter(l => l.type === "Warehouse" || l.type === "Store") // Filter to Warehouses
      .filter(l => l.name.toLowerCase().includes(searchQuery.toLowerCase()) || 
                   (l.address && l.address.toLowerCase().includes(searchQuery.toLowerCase()))
    );
  }, [locations, searchQuery]);

  const columns: Column<Location>[] = [
    { header: "Warehouse Name", key: "name" },
    { header: "Location", key: "address" },
    { 
      header: "Total Capacity", 
      key: "maxCapacity",
      render: (_, row) => row.maxCapacity ? row.maxCapacity.toLocaleString() : "0"
    },
    { 
      header: "Current Stock", 
      key: "currentStock", // Changed from 'id' to avoid duplicate keys in DataTable
      render: (_, row) => getWarehouseStock(row.id).toLocaleString()
    },
    { 
      header: "Available Capacity", 
      key: "availableCapacity", // Changed from 'id' to avoid duplicate keys in DataTable
      render: (_, row) => {
        const currentStock = getWarehouseStock(row.id);
        const maxCapacity = row.maxCapacity || 0;
        const available = Math.max(0, maxCapacity - currentStock);
        return available.toLocaleString();
      }
    },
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
    setFormData({ status: "Active", type: "Warehouse", maxCapacity: 1000 });
    setShowModal(true);
  };

  const handleEdit = (warehouse: Location) => {
    setModalMode("edit");
    setSelectedLocation(warehouse);
    setFormData(warehouse);
    setShowModal(true);
  };

  const handleDelete = async (id: string) => {
    if (!confirm("Are you sure you want to delete this warehouse?")) return;
    
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/locations/${id}/`, {
        method: 'DELETE',
        headers: getHeaders(),
      });
      if (res.ok) {
        setLocations(locations.filter(l => l.id !== id));
        toast.success("Warehouse deleted successfully");
      } else {
        toast.error("Failed to delete warehouse");
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  const handleSave = async () => {
    if (!formData.name || !formData.maxCapacity) {
      toast.error("Name and Capacity are required");
      return;
    }

    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const isEdit = modalMode === "edit";
      const url = isEdit ? `${BASE_INV}/locations/${selectedLocation?.id}/` : `${BASE_INV}/locations/`;
      
      const payload = { ...formData };
      if (!payload.type) payload.type = "Warehouse";
      if (!payload.gpsEnabled) payload.gpsEnabled = false;
      if (!payload.geoFenceEnabled) payload.geoFenceEnabled = false;
      if (!payload.gpsRequired) payload.gpsRequired = false;

      const res = await fetch(url, {
        method: isEdit ? 'PUT' : 'POST',
        headers: getHeaders(),
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        const saved = await res.json();
        if (isEdit) {
          setLocations(locations.map(l => l.id === saved.id ? saved : l));
          toast.success("Warehouse updated successfully");
        } else {
          setLocations([...locations, saved]);
          toast.success("Warehouse created successfully");
        }
        setShowModal(false);
      } else {
        const err = await res.json();
        toast.error(err.error || "Failed to save warehouse");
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
            placeholder="Search warehouses..." 
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="pl-9 bg-slate-50"
          />
        </div>
        {isAdmin && (
          <Button onClick={handleAdd} className="bg-blue-600 hover:bg-blue-700">
            <Plus className="w-4 h-4 mr-2" />
            Add Warehouse
          </Button>
        )}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <DataTable columns={columns} data={filteredWarehouses} />
      </div>

      <GlassModal 
        isOpen={showModal} 
        onClose={() => setShowModal(false)} 
        title={modalMode === "add" ? "Add New Warehouse" : "Edit Warehouse"}
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-2 col-span-2">
              <Label>Warehouse Name *</Label>
              <Input 
                value={formData.name || ""} 
                onChange={(e) => setFormData({...formData, name: e.target.value})} 
                placeholder="Enter warehouse name"
              />
            </div>
            <div className="space-y-2 col-span-2">
              <Label>Location / Address</Label>
              <Input 
                value={formData.address || ""} 
                onChange={(e) => setFormData({...formData, address: e.target.value})} 
                placeholder="Enter complete address"
              />
            </div>
            <div className="space-y-2">
              <Label>Maximum Capacity (Units) *</Label>
              <Input 
                type="number"
                value={formData.maxCapacity || ""} 
                onChange={(e) => setFormData({...formData, maxCapacity: parseInt(e.target.value, 10)})} 
                placeholder="e.g. 10000"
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
            <Button onClick={handleSave} className="bg-blue-600 hover:bg-blue-700">Save Warehouse</Button>
          </div>
        </div>
      </GlassModal>
    </div>
  );
}
