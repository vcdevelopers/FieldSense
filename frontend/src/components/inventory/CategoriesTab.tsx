import React, { useState, useMemo } from "react";
import { FolderTree, Plus, Edit, Trash2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DataTable, Column } from "@/components/ui/DataTable";
import { GlassModal } from "@/components/ui/GlassModal";
import { toast } from "sonner";
import { useMasterData, Category } from "@/contexts/MasterDataContext";

export function CategoriesTab() {
  const { categories, setCategories } = useMasterData();
  const [searchQuery, setSearchQuery] = useState("");
  const [showModal, setShowModal] = useState(false);
  const [modalMode, setModalMode] = useState<"add" | "edit">("add");
  const [selectedCategory, setSelectedCategory] = useState<Category | null>(null);
  
  // Form state
  const [formData, setFormData] = useState<Partial<Category>>({});
  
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

  const filteredCategories = useMemo(() => {
    return categories.filter(c => 
      c.name.toLowerCase().includes(searchQuery.toLowerCase())
    );
  }, [categories, searchQuery]);

  const columns: Column<Category>[] = [
    { header: "Name", key: "name" },
    { 
      header: "Parent Category", 
      key: "parentCategory",
      render: (_, row) => row.parentCategory ? getCategoryName(row.parentCategory) : "-"
    },
    { header: "Type", key: "type" },
    { header: "Description", key: "description" },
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
    setFormData({ status: "Active", type: "Physical" });
    setShowModal(true);
  };

  const handleEdit = (category: Category) => {
    setModalMode("edit");
    setSelectedCategory(category);
    setFormData(category);
    setShowModal(true);
  };

  const handleDelete = async (id: string) => {
    if (!confirm("Are you sure you want to delete this category?")) return;
    
    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const res = await fetch(`${BASE_INV}/categories/${id}/`, {
        method: 'DELETE',
        headers: getHeaders(),
      });
      if (res.ok) {
        setCategories(categories.filter(c => c.id !== id));
        toast.success("Category deleted successfully");
      } else {
        toast.error("Failed to delete category");
      }
    } catch (e) {
      toast.error("Network error");
    }
  };

  const handleSave = async () => {
    if (!formData.name) {
      toast.error("Name is required");
      return;
    }

    try {
      const BASE_INV = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api/inventory` : `/api/inventory`;
      const isEdit = modalMode === "edit";
      const url = isEdit ? `${BASE_INV}/categories/${selectedCategory?.id}/` : `${BASE_INV}/categories/`;
      
      const payload = { ...formData };

      const res = await fetch(url, {
        method: isEdit ? 'PUT' : 'POST',
        headers: getHeaders(),
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        const saved = await res.json();
        if (isEdit) {
          setCategories(categories.map(c => c.id === saved.id ? saved : c));
          toast.success("Category updated successfully");
        } else {
          setCategories([...categories, saved]);
          toast.success("Category created successfully");
        }
        setShowModal(false);
      } else {
        const err = await res.json();
        toast.error(err.error || "Failed to save category");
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
            placeholder="Search categories..." 
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="pl-9 bg-slate-50"
          />
        </div>
        {isAdmin && (
          <Button onClick={handleAdd} className="bg-blue-600 hover:bg-blue-700">
            <Plus className="w-4 h-4 mr-2" />
            Add Category
          </Button>
        )}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <DataTable columns={columns} data={filteredCategories} />
      </div>

      <GlassModal 
        isOpen={showModal} 
        onClose={() => setShowModal(false)} 
        title={modalMode === "add" ? "Add New Category" : "Edit Category"}
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-2 col-span-2">
              <Label>Category Name *</Label>
              <Input 
                value={formData.name || ""} 
                onChange={(e) => setFormData({...formData, name: e.target.value})} 
                placeholder="Enter category name"
              />
            </div>
            <div className="space-y-2">
              <Label>Parent Category</Label>
              <Select value={formData.parentCategory || "none"} onValueChange={(val) => setFormData({...formData, parentCategory: val === "none" ? "" : val})}>
                <SelectTrigger><SelectValue placeholder="Select Parent Category (Optional)" /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">None</SelectItem>
                  {categories.filter(c => c.id !== selectedCategory?.id).map(c => (
                    <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label>Type</Label>
              <Select value={formData.type || "Physical"} onValueChange={(val: any) => setFormData({...formData, type: val})}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="Physical">Physical</SelectItem>
                  <SelectItem value="Service">Service</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2 col-span-2">
              <Label>Description</Label>
              <Input 
                value={formData.description || ""} 
                onChange={(e) => setFormData({...formData, description: e.target.value})} 
                placeholder="Optional description"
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
            <Button onClick={handleSave} className="bg-blue-600 hover:bg-blue-700">Save Category</Button>
          </div>
        </div>
      </GlassModal>
    </div>
  );
}
