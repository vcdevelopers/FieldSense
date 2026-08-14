import React, { useState, useMemo } from "react";
import { Package, Plus, Edit, Trash2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DataTable, Column } from "@/components/ui/DataTable";
import { GlassModal } from "@/components/ui/GlassModal";
import { toast } from "sonner";
import { useMasterData, Product } from "@/contexts/MasterDataContext";

export function ProductsTab() {
  const { products, setProducts, categories, uoms } = useMasterData();
  const [searchQuery, setSearchQuery] = useState("");
  const [showModal, setShowModal] = useState(false);
  const [modalMode, setModalMode] = useState<"add" | "edit">("add");
  const [selectedProduct, setSelectedProduct] = useState<Product | null>(null);
  
  // Form state
  const [formData, setFormData] = useState<Partial<Product>>({});
  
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

  const getCategoryName = (id: string) => categories.find(c => c.id === id)?.name || id;
  const getUomName = (id: string) => uoms.find(u => u.id === id)?.name || id;

  const filteredProducts = useMemo(() => {
    return products.filter(p => 
      p.name.toLowerCase().includes(searchQuery.toLowerCase()) || 
      p.sku.toLowerCase().includes(searchQuery.toLowerCase())
    );
  }, [products, searchQuery]);

  const columns: Column<Product>[] = [
    { 
      header: "Image", 
      key: "productImage",
      render: (_, row) => (
        <div className="w-10 h-10 rounded-md overflow-hidden bg-slate-100 flex items-center justify-center border border-slate-200">
          {row.productImage ? (
            <img src={row.productImage} alt={row.name} className="w-full h-full object-cover" />
          ) : (
            <Package className="w-5 h-5 text-slate-400" />
          )}
        </div>
      )
    },
    { header: "Name", key: "name" },
    { header: "SKU", key: "sku" },
    { 
      header: "Category", 
      key: "category",
      render: (_, row) => getCategoryName(row.category)
    },
    { 
      header: "Unit", 
      key: "uom",
      render: (_, row) => getUomName(row.uom)
    },
    { 
      header: "Price", 
      key: "sellingPrice",
      render: (_, row) => `₹${row.sellingPrice?.toFixed(2) || '0.00'}`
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
    setFormData({ status: "Active" });
    setShowModal(true);
  };

  const handleEdit = (product: Product) => {
    setModalMode("edit");
    setSelectedProduct(product);
    setFormData(product);
    setShowModal(true);
  };

  const handleDelete = async (id: string) => {
    if (!confirm("Are you sure you want to delete this product?")) return;
    
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/products/${id}/`, {
        method: 'DELETE',
        headers: getHeaders(),
      });
      if (res.ok) {
        setProducts(products.filter(p => p.id !== id));
        toast.success("Product deleted successfully");
      } else {
        toast.error("Failed to delete product");
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  const handleSave = async () => {
    if (!formData.name || !formData.sku) {
      toast.error("Name and SKU are required");
      return;
    }

    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const isEdit = modalMode === "edit";
      const url = isEdit ? `${BASE_INV}/products/${selectedProduct?.id}/` : `${BASE_INV}/products/`;
      
      const payload = { ...formData };
      if (!isEdit && !payload.productId) {
        payload.productId = `PID-${Math.floor(10000 + Math.random() * 90000)}`;
      }

      const res = await fetch(url, {
        method: isEdit ? 'PUT' : 'POST',
        headers: getHeaders(),
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        const saved = await res.json();
        if (isEdit) {
          setProducts(products.map(p => p.id === saved.id ? saved : p));
          toast.success("Product updated successfully");
        } else {
          setProducts([...products, saved]);
          toast.success("Product created successfully");
        }
        setShowModal(false);
      } else {
        const err = await res.json();
        toast.error(err.error || "Failed to save product");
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
            placeholder="Search products..." 
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="pl-9 bg-slate-50"
          />
        </div>
        {isAdmin && (
          <Button onClick={handleAdd} className="bg-blue-600 hover:bg-blue-700">
            <Plus className="w-4 h-4 mr-2" />
            Add Product
          </Button>
        )}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <DataTable columns={columns} data={filteredProducts} />
      </div>

      <GlassModal 
        isOpen={showModal} 
        onClose={() => setShowModal(false)} 
        title={modalMode === "add" ? "Add New Product" : "Edit Product"}
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-2">
              <Label>Product Name *</Label>
              <Input 
                value={formData.name || ""} 
                onChange={(e) => setFormData({...formData, name: e.target.value})} 
                placeholder="Enter product name"
              />
            </div>
            <div className="space-y-2">
              <Label>SKU / Code *</Label>
              <Input 
                value={formData.sku || ""} 
                onChange={(e) => setFormData({...formData, sku: e.target.value})} 
                placeholder="Enter SKU"
              />
            </div>
            <div className="space-y-2">
              <Label>Category</Label>
              <Select value={formData.category || ""} onValueChange={(val) => setFormData({...formData, category: val})}>
                <SelectTrigger><SelectValue placeholder="Select Category" /></SelectTrigger>
                <SelectContent>
                  {categories.map(c => (
                    <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label>Unit of Measure (UOM)</Label>
              <Select value={formData.uom || ""} onValueChange={(val) => setFormData({...formData, uom: val})}>
                <SelectTrigger><SelectValue placeholder="Select Unit" /></SelectTrigger>
                <SelectContent>
                  {uoms.map(u => (
                    <SelectItem key={u.id} value={u.id}>{u.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label>Selling Price</Label>
              <Input 
                type="number"
                value={formData.sellingPrice || ""} 
                onChange={(e) => setFormData({...formData, sellingPrice: parseFloat(e.target.value)})} 
                placeholder="0.00"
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
            <div className="space-y-2 col-span-2">
              <Label>Product Image URL</Label>
              <Input 
                value={formData.productImage || ""} 
                onChange={(e) => setFormData({...formData, productImage: e.target.value})} 
                placeholder="https://example.com/image.png"
              />
            </div>
          </div>
          <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
            <Button variant="outline" onClick={() => setShowModal(false)}>Cancel</Button>
            <Button onClick={handleSave} className="bg-blue-600 hover:bg-blue-700">Save Product</Button>
          </div>
        </div>
      </GlassModal>
    </div>
  );
}
