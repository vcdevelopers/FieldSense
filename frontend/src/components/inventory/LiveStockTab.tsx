import React, { useState, useEffect, useMemo } from "react";
import { Activity, Search, RefreshCw, Filter, AlertTriangle, Plus } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { DataTable, Column } from "@/components/ui/DataTable";
import { GlassModal } from "@/components/ui/GlassModal";
import { useMasterData } from "@/contexts/MasterDataContext";
import { toast } from "sonner";

export function LiveStockTab() {
  const { products, locations, categories, uoms } = useMasterData();
  const [stockLevels, setStockLevels] = useState<any[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  
  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [warehouseFilter, setWarehouseFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");

  const [showUpdateModal, setShowUpdateModal] = useState(false);
  const [updateForm, setUpdateForm] = useState({ productId: "", locationId: "", quantity: 0 });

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

  const fetchStockLevels = async () => {
    setIsLoading(true);
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/stock-levels/`, { headers: getHeaders() });
      if (res.ok) {
        const data = await res.json();
        setStockLevels(Array.isArray(data) ? data : []);
      } else {
        toast.error("Failed to refresh live stock");
      }
    } catch (e) {
      console.error("Error fetching stock levels", e);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchStockLevels();
    const interval = setInterval(fetchStockLevels, 30000); // refresh every 30s
    return () => clearInterval(interval);
  }, []);

  const getProduct = (id: string) => products.find(p => p.id === id);
  const getLocationName = (id: string) => locations.find(l => l.id === id)?.name || id;
  const getUomName = (id: string) => uoms.find(u => u.id === id)?.name || id;
  const getCategoryName = (id: string) => categories.find(c => c.id === id)?.name || id;

  const getStockStatus = (quantity: number) => {
    if (quantity <= 0) return "Out of Stock";
    if (quantity < 50) return "Low Stock"; // Simple hardcoded threshold for simplicity
    return "In Stock";
  };

  const handleUpdateStock = async () => {
    if (!updateForm.productId || !updateForm.locationId) {
      toast.error("Please select product and warehouse");
      return;
    }
    
    const existing = stockLevels.find(s => s.productId === updateForm.productId && s.locationId === updateForm.locationId);
    const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
    const method = existing ? "PUT" : "POST";
    const url = existing ? `${BASE_INV}/stock-levels/${existing.id}/` : `${BASE_INV}/stock-levels/`;
    
    const payload = existing ? {
      ...existing,
      quantityAvailable: updateForm.quantity
    } : {
      productId: updateForm.productId,
      locationId: updateForm.locationId,
      quantityAvailable: updateForm.quantity,
      quantityReserved: 0
    };
    
    try {
      const res = await fetch(url, {
        method,
        headers: getHeaders(),
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        toast.success("Stock updated successfully");
        setShowUpdateModal(false);
        fetchStockLevels();
      } else {
        toast.error("Failed to update stock");
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  // Combine stock level with product details for filtering
  const enrichedStock = useMemo(() => {
    // Aggregate stock by product and warehouse
    const aggregated: Record<string, any> = {};
    
    stockLevels.forEach(stock => {
      const key = `${stock.productId}_${stock.locationId}`;
      if (!aggregated[key]) {
        aggregated[key] = { ...stock };
      } else {
        aggregated[key].quantityAvailable += (stock.quantityAvailable || 0);
      }
    });

    return Object.values(aggregated).map(stock => {
      const product = getProduct(stock.productId);
      return {
        ...stock,
        productName: product?.name || "Unknown Product",
        sku: product?.sku || "-",
        category: product?.category || "",
        uom: product?.uom || "",
        status: getStockStatus(stock.quantityAvailable)
      };
    });
  }, [stockLevels, products]);

  const stockAlerts = useMemo(() => {
    return enrichedStock.filter(item => item.status === "Low Stock" || item.status === "Out of Stock");
  }, [enrichedStock]);

  const filteredStock = useMemo(() => {
    return enrichedStock.filter(item => {
      const matchesSearch = item.productName.toLowerCase().includes(searchQuery.toLowerCase()) || 
                            item.sku.toLowerCase().includes(searchQuery.toLowerCase());
      const matchesWarehouse = warehouseFilter === "all" || item.locationId === warehouseFilter;
      const matchesStatus = statusFilter === "all" || item.status === statusFilter;
      
      return matchesSearch && matchesWarehouse && matchesStatus;
    });
  }, [enrichedStock, searchQuery, warehouseFilter, statusFilter]);

  const columns: Column<any>[] = [
    { header: "Product Name", key: "productName" },
    { header: "SKU / Code", key: "sku" },
    { 
      header: "Warehouse", 
      key: "locationId",
      render: (_, row) => getLocationName(row.locationId)
    },
    { 
      header: "Category", 
      key: "category",
      render: (_, row) => getCategoryName(row.category)
    },
    { 
      header: "Available Qty", 
      key: "quantityAvailable",
      render: (_, row) => (
        <span className="font-semibold text-slate-800">
          {(row.quantityAvailable || 0).toLocaleString()}
        </span>
      )
    },
    { 
      header: "Unit", 
      key: "uom",
      render: (_, row) => getUomName(row.uom)
    },
    {
      header: "Stock Status",
      key: "status",
      render: (_, row) => {
        let colors = "bg-green-100 text-green-700";
        if (row.status === "Low Stock") colors = "bg-orange-100 text-orange-700";
        if (row.status === "Out of Stock") colors = "bg-red-100 text-red-700";
        
        return (
          <span className={`px-2 py-1 rounded-full text-xs font-medium ${colors}`}>
            {row.status}
          </span>
        );
      }
    }
  ];

  return (
    <div className="space-y-4">
      <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm space-y-4">
        <div className="flex justify-between items-center">
          <h3 className="text-lg font-semibold text-slate-800 flex items-center">
            <Activity className="w-5 h-5 mr-2 text-blue-600" />
            Live Stock Status
          </h3>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={fetchStockLevels} disabled={isLoading}>
              <RefreshCw className={`w-4 h-4 mr-2 ${isLoading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
            {isAdmin && (
              <Button size="sm" onClick={() => setShowUpdateModal(true)} className="bg-blue-600 hover:bg-blue-700">
                <Plus className="w-4 h-4 mr-2" />
                Update Stock
              </Button>
            )}
          </div>
        </div>

        {isAdmin && stockAlerts.length > 0 && (
          <div className="bg-orange-50 border border-orange-200 rounded-lg p-4">
            <div className="flex items-center gap-2 text-orange-800 font-semibold mb-2">
              <AlertTriangle className="w-5 h-5 text-orange-600" />
              Stock Alerts ({stockAlerts.length} items require attention)
            </div>
            <div className="space-y-2 max-h-32 overflow-y-auto pr-2 custom-scrollbar">
              {stockAlerts.map(alert => (
                <div key={alert.id} className="flex justify-between items-center bg-white p-2 rounded border border-orange-100 text-sm">
                  <div className="flex flex-col">
                    <span className="font-medium text-slate-800">{alert.productName} ({alert.sku})</span>
                    <span className="text-slate-500 text-xs">Warehouse: {getLocationName(alert.locationId)}</span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-semibold text-slate-700">{alert.quantityAvailable} {getUomName(alert.uom)}</span>
                    <span className={`px-2 py-1 rounded-full text-xs font-medium ${alert.status === 'Out of Stock' ? 'bg-red-100 text-red-700' : 'bg-orange-100 text-orange-700'}`}>
                      {alert.status}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
        
        <div className="flex gap-4 flex-wrap">
          <div className="relative w-64">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
            <Input 
              placeholder="Search product or SKU..." 
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-9 bg-slate-50"
            />
          </div>
          
          <div className="w-48">
            <Select value={warehouseFilter} onValueChange={setWarehouseFilter}>
              <SelectTrigger className="bg-slate-50"><SelectValue placeholder="Warehouse" /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Warehouses</SelectItem>
                {locations.filter(l => l.type === "Warehouse" || l.type === "Store").map(w => (
                  <SelectItem key={w.id} value={w.id}>{w.name}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="w-48">
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger className="bg-slate-50"><SelectValue placeholder="Status" /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Statuses</SelectItem>
                <SelectItem value="In Stock">In Stock</SelectItem>
                <SelectItem value="Low Stock">Low Stock</SelectItem>
                <SelectItem value="Out of Stock">Out of Stock</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <DataTable columns={columns} data={filteredStock} />
      </div>

      <GlassModal isOpen={showUpdateModal} onClose={() => setShowUpdateModal(false)} title="Update Stock">
        <div className="space-y-4">
          <div className="space-y-2">
            <Label>Product</Label>
            <Select 
              value={updateForm.productId} 
              onValueChange={(val) => {
                const existing = stockLevels.find(s => s.productId === val && s.locationId === updateForm.locationId);
                setUpdateForm({...updateForm, productId: val, quantity: existing ? existing.quantityAvailable : 0});
              }}
            >
              <SelectTrigger><SelectValue placeholder="Select Product" /></SelectTrigger>
              <SelectContent>
                {products.map(p => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          
          <div className="space-y-2">
            <Label>Warehouse</Label>
            <Select 
              value={updateForm.locationId} 
              onValueChange={(val) => {
                const existing = stockLevels.find(s => s.productId === updateForm.productId && s.locationId === val);
                setUpdateForm({...updateForm, locationId: val, quantity: existing ? existing.quantityAvailable : 0});
              }}
            >
              <SelectTrigger><SelectValue placeholder="Select Warehouse" /></SelectTrigger>
              <SelectContent>
                {locations.filter(l => l.type === "Warehouse" || l.type === "Store").map(w => (
                  <SelectItem key={w.id} value={w.id}>{w.name}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          
          <div className="space-y-2">
            <Label>Quantity Available</Label>
            <Input 
              type="number" 
              min="0"
              value={updateForm.quantity} 
              onChange={(e) => setUpdateForm({...updateForm, quantity: parseInt(e.target.value) || 0})} 
            />
          </div>
          
          <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
            <Button variant="outline" onClick={() => setShowUpdateModal(false)}>Cancel</Button>
            <Button onClick={handleUpdateStock} className="bg-blue-600 hover:bg-blue-700">Save Stock</Button>
          </div>
        </div>
      </GlassModal>
    </div>
  );
}
