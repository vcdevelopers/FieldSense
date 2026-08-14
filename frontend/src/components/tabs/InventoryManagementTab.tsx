import React, { useState } from "react";
import { Package, Warehouse, Users, Activity, FolderTree } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ProductsTab } from "@/components/inventory/ProductsTab";
import { CategoriesTab } from "@/components/inventory/CategoriesTab";
import { WarehousesTab } from "@/components/inventory/WarehousesTab";
import { VendorsTab } from "@/components/inventory/VendorsTab";
import { LiveStockTab } from "@/components/inventory/LiveStockTab";
import { VendorApprovalsTab } from "@/components/inventory/VendorApprovalsTab";
import { useMasterData } from "@/contexts/MasterDataContext";

export default function InventoryManagementTab() {
  const { loadInventoryData } = useMasterData();

  // Load data when inventory module is mounted
  React.useEffect(() => {
    if (loadInventoryData) {
      loadInventoryData();
    }
  }, [loadInventoryData]);

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center mb-6">
        <div>
          <h2 className="text-2xl font-bold text-slate-800 tracking-tight">Inventory Management</h2>
          <p className="text-slate-500 mt-1">Manage products, warehouses, vendors, and live stock seamlessly.</p>
        </div>
      </div>

      <Tabs defaultValue="products" className="w-full">
        <TabsList className="bg-white border-b border-slate-200 rounded-none w-full justify-start h-14 p-0">
          <TabsTrigger
            value="products"
            className="data-[state=active]:border-b-2 data-[state=active]:border-blue-600 data-[state=active]:text-blue-600 rounded-none h-14 px-6 font-medium text-slate-600 hover:text-slate-900 transition-colors"
          >
            <Package className="w-4 h-4 mr-2" />
            Products
          </TabsTrigger>
          <TabsTrigger
            value="categories"
            className="data-[state=active]:border-b-2 data-[state=active]:border-blue-600 data-[state=active]:text-blue-600 rounded-none h-14 px-6 font-medium text-slate-600 hover:text-slate-900 transition-colors"
          >
            <FolderTree className="w-4 h-4 mr-2" />
            Categories
          </TabsTrigger>
          <TabsTrigger
            value="warehouses"
            className="data-[state=active]:border-b-2 data-[state=active]:border-blue-600 data-[state=active]:text-blue-600 rounded-none h-14 px-6 font-medium text-slate-600 hover:text-slate-900 transition-colors"
          >
            <Warehouse className="w-4 h-4 mr-2" />
            Warehouses
          </TabsTrigger>
          <TabsTrigger
            value="vendors"
            className="data-[state=active]:border-b-2 data-[state=active]:border-blue-600 data-[state=active]:text-blue-600 rounded-none h-14 px-6 font-medium text-slate-600 hover:text-slate-900 transition-colors"
          >
            <Users className="w-4 h-4 mr-2" />
            Vendors
          </TabsTrigger>
          <TabsTrigger
            value="livestock"
            className="data-[state=active]:border-b-2 data-[state=active]:border-blue-600 data-[state=active]:text-blue-600 rounded-none h-14 px-6 font-medium text-slate-600 hover:text-slate-900 transition-colors"
          >
            <Activity className="w-4 h-4 mr-2" />
            Live Stock
          </TabsTrigger>
          <TabsTrigger
            value="approvals"
            className="data-[state=active]:border-b-2 data-[state=active]:border-blue-600 data-[state=active]:text-blue-600 rounded-none h-14 px-6 font-medium text-slate-600 hover:text-slate-900 transition-colors"
          >
            <Users className="w-4 h-4 mr-2" />
            Approvals
          </TabsTrigger>
        </TabsList>

        <div className="mt-6">
          <TabsContent value="products" className="m-0 focus-visible:outline-none">
            <ProductsTab />
          </TabsContent>
          <TabsContent value="categories" className="m-0 focus-visible:outline-none">
            <CategoriesTab />
          </TabsContent>
          <TabsContent value="warehouses" className="m-0 focus-visible:outline-none">
            <WarehousesTab />
          </TabsContent>
          <TabsContent value="vendors" className="m-0 focus-visible:outline-none">
            <VendorsTab />
          </TabsContent>
          <TabsContent value="livestock" className="m-0 focus-visible:outline-none">
            <LiveStockTab />
          </TabsContent>
          <TabsContent value="approvals" className="m-0 focus-visible:outline-none">
            <VendorApprovalsTab />
          </TabsContent>
        </div>
      </Tabs>
    </div>
  );
}
