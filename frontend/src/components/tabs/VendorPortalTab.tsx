import React, { useState, useEffect } from "react";
import { 
  PackageCheck, ShoppingCart, Activity, AlertTriangle, CheckCircle2, DollarSign, TrendingUp, Clock
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { DataTable, Column } from "@/components/ui/DataTable";
import { toast } from "sonner";
import { GlassModal } from "@/components/ui/GlassModal";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { usePermissions } from "@/hooks/usePermissions";
import { useMasterData } from "@/contexts/MasterDataContext";
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";

const API = "";

export default function VendorPortalTab() {
  const { hasPermission } = usePermissions();
  const { products, loadInventoryData } = useMasterData();
  const [activeSubTab, setActiveSubTab] = useState("dashboard");
  const employeeUserId = sessionStorage.getItem("userId");
  const [actualVendorId, setActualVendorId] = useState("");

  const [vendorProducts, setVendorProducts] = useState([]);
  const [purchaseOrders, setPurchaseOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  
  // Modals
  const [isProductModalOpen, setIsProductModalOpen] = useState(false);
  const [newProduct, setNewProduct] = useState({ productId: "", vendorSku: "", purchasePrice: 0, minimumOrderQuantity: 1, leadTimeDays: 7 });

  const [isQuoteModalOpen, setIsQuoteModalOpen] = useState(false);
  const [quotingProduct, setQuotingProduct] = useState<any>(null);
  const [quoteDetails, setQuoteDetails] = useState({ purchasePrice: 0, vendorSku: "", minimumOrderQuantity: 1, leadTimeDays: 7 });

  const fetchData = async () => {
    setLoading(true);
    try {
      // First resolve the real Vendor ID using the Employee userId
      let resolvedVendorId = actualVendorId;
      if (!resolvedVendorId) {
        const vRes = await fetch(`${API}/api/inventory/vendors/?user=${employeeUserId}`);
        if (vRes.ok) {
          const vData = await vRes.json();
          if (vData && vData.length > 0) {
            resolvedVendorId = vData[0].id;
            setActualVendorId(resolvedVendorId);
          }
        }
      }

      if (!resolvedVendorId) {
         setLoading(false);
         return; // Wait until vendor profile is loaded
      }

      const [vpRes, poRes] = await Promise.all([
        fetch(`${API}/api/inventory/vendor-products/?vendorId=${resolvedVendorId}`),
        fetch(`${API}/api/inventory/purchase-orders/?vendorId=${resolvedVendorId}`)
      ]);
      if(vpRes.ok) setVendorProducts(await vpRes.json());
      if(poRes.ok) setPurchaseOrders(await poRes.json());
    } catch(e) {
      console.error("Error fetching vendor data", e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if(employeeUserId) fetchData();
  }, [actualVendorId, employeeUserId]);

  useEffect(() => {
    if (loadInventoryData) {
      loadInventoryData();
    }
  }, [loadInventoryData]);

  const handleAddProduct = async () => {
    try {
      const res = await fetch(`${API}/api/inventory/vendor-products/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...newProduct, vendorId: actualVendorId })
      });
      if(res.ok) {
        toast.success("Product proposal submitted");
        setIsProductModalOpen(false);
        fetchData();
      } else {
        toast.error("Failed to submit product");
      }
    } catch(e) {
      toast.error("Error submitting product");
    }
  };

  const handleQuoteSubmit = async () => {
    if (!quotingProduct) return;
    try {
      const res = await fetch(`${API}/api/inventory/vendor-products/${quotingProduct.id}/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...quoteDetails, status: 'SUBMITTED' })
      });
      if(res.ok) {
        toast.success("Quote submitted to Admin!");
        setIsQuoteModalOpen(false);
        fetchData();
      } else {
        toast.error("Failed to submit quote");
      }
    } catch(e) {
      toast.error("Error submitting quote");
    }
  };

  const updatePOStatus = async (poId: string, status: string) => {
    try {
      const res = await fetch(`${API}/api/inventory/purchase-orders/${poId}/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status })
      });
      if(res.ok) {
        toast.success(`PO marked as ${status}`);
        fetchData();
      } else {
        toast.error("Failed to update PO");
      }
    } catch(e) {
      toast.error("Error updating PO");
    }
  };

  const productColumns: Column<any>[] = [
    { 
      key: "productId", 
      header: "Product Name", 
      render: (val) => {
        const prod = products.find(p => p.id === val);
        return prod ? `${prod.name} (${prod.sku})` : String(val);
      }
    },
    { key: "vendorSku", header: "Vendor SKU" },
    { key: "purchasePrice", header: "Price", render: (val) => `₹${val}` },
    { key: "minimumOrderQuantity", header: "MOQ" },
    { key: "status", header: "Status", render: (val, row) => (
      <div className="flex flex-col gap-1">
        <span className={`px-2 py-1 rounded-full text-xs self-start font-medium ${
          val === 'APPROVED' ? 'bg-green-100 text-green-700' :
          val === 'REQUESTED' ? 'bg-blue-100 text-blue-700' :
          val === 'REJECTED' ? 'bg-red-100 text-red-700' : 'bg-yellow-100 text-yellow-700'
        }`}>
          {val === 'REQUESTED' ? 'RFP Received' : val as string}
        </span>
        {val === 'REJECTED' && row.rejectionReason && (
          <span className="text-[10px] text-red-600 font-medium max-w-[150px]" title={row.rejectionReason}>
            Reason: {row.rejectionReason}
          </span>
        )}
      </div>
    ) },
    { 
      key: "id", 
      header: "Actions", 
      render: (id, row) => (
        row.status === 'REQUESTED' ? (
          <Button 
            size="sm" 
            onClick={() => {
              setQuotingProduct(row);
              setQuoteDetails({ purchasePrice: 0, vendorSku: "", minimumOrderQuantity: 1, leadTimeDays: 7 });
              setIsQuoteModalOpen(true);
            }} 
            className="bg-blue-600 hover:bg-blue-700 text-white"
          >
            Submit Quote
          </Button>
        ) : null
      ) 
    }
  ];

  const poColumns: Column<any>[] = [
    { key: "poNumber", header: "PO Number" },
    { key: "grandTotal", header: "Total Value", render: (val) => `₹${val}` },
    { key: "expectedDeliveryDate", header: "Delivery By" },
    { key: "status", header: "Status", render: (val) => (
      <span className="font-semibold text-primary">{val as string}</span>
    ) },
    { key: "id", header: "Actions", render: (id, row) => (
      row.status === 'SENT_TO_VENDOR' ? (
        <div className="flex gap-2">
          <Button size="sm" onClick={() => updatePOStatus(id as string, 'CONFIRMED')} className="bg-green-600 hover:bg-green-700 text-white">Accept</Button>
          <Button size="sm" variant="destructive" onClick={() => updatePOStatus(id as string, 'CANCELLED')}>Reject</Button>
        </div>
      ) : row.status === 'CONFIRMED' ? (
        <Button size="sm" variant="outline" disabled>Awaiting Receipt</Button>
      ) : null
    ) }
  ];

  // Dummy chart data for vendor revenue
  const revenueData = [
    { name: "Jan", revenue: 12000 },
    { name: "Feb", revenue: 18000 },
    { name: "Mar", revenue: 25000 },
    { name: "Apr", revenue: 21000 },
    { name: "May", revenue: 32000 },
    { name: "Jun", revenue: 45000 },
  ];

  // Calculate some KPIs
  const totalRevenue = purchaseOrders.filter((po: any) => po.status === 'RECEIVED' || po.status === 'CONFIRMED')
    .reduce((sum: number, po: any) => sum + (po.grandTotal || 0), 0);
  
  const pendingPOs = purchaseOrders.filter((po: any) => po.status === 'SENT_TO_VENDOR');
  const recentPOs = purchaseOrders.slice(0, 5);

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Vendor Portal</h2>
          <p className="text-muted-foreground">Manage your products and purchase orders.</p>
        </div>
      </div>

      <Tabs value={activeSubTab} onValueChange={setActiveSubTab} className="space-y-4">
        <TabsList>
          {hasPermission('dashboard', 'view') && <TabsTrigger value="dashboard"><Activity className="w-4 h-4 mr-2" /> Dashboard</TabsTrigger>}
          {hasPermission('vendor_products', 'view') && <TabsTrigger value="products"><PackageCheck className="w-4 h-4 mr-2" /> My Products</TabsTrigger>}
          {hasPermission('purchase_orders', 'view') && <TabsTrigger value="orders"><ShoppingCart className="w-4 h-4 mr-2" /> Purchase Orders</TabsTrigger>}
        </TabsList>

        {hasPermission('dashboard', 'view') && <TabsContent value="dashboard" className="space-y-6">
          <div className="grid gap-4 grid-cols-2 xl:grid-cols-4">
            <Card className="bg-gradient-to-br from-primary/10 to-transparent border-primary/20 shadow-sm">
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Total Revenue</CardTitle>
                <DollarSign className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-black text-primary">₹{totalRevenue.toLocaleString()}</div>
                <p className="text-xs text-muted-foreground mt-1 flex items-center"><TrendingUp className="w-3 h-3 mr-1 text-emerald-500" /> +14% from last month</p>
              </CardContent>
            </Card>
            <Card className="shadow-sm border-black/5 dark:border-white/5">
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Pending POs</CardTitle>
                <AlertTriangle className="h-4 w-4 text-yellow-500" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold">{pendingPOs.length}</div>
                <p className="text-xs text-muted-foreground mt-1">Requires your action</p>
              </CardContent>
            </Card>
            <Card className="shadow-sm border-black/5 dark:border-white/5">
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">Approved Products</CardTitle>
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold">{vendorProducts.filter((vp: any) => vp.status === 'APPROVED').length}</div>
                <p className="text-xs text-muted-foreground mt-1">Active in catalog</p>
              </CardContent>
            </Card>
            <Card className="shadow-sm border-black/5 dark:border-white/5">
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-sm font-medium">New Requests</CardTitle>
                <Activity className="h-4 w-4 text-blue-500" />
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold text-blue-600">{vendorProducts.filter((vp: any) => vp.status === 'REQUESTED').length}</div>
                <p className="text-xs text-muted-foreground mt-1">Pending Quotes</p>
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-6 grid-cols-1 lg:grid-cols-7">
            <Card className="md:col-span-4 shadow-sm border-black/5 dark:border-white/5">
              <CardHeader>
                <CardTitle>Revenue Overview</CardTitle>
                <CardDescription>Your earnings over the last 6 months</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="h-[250px] sm:h-[300px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={revenueData} margin={{ top: 10, right: 30, left: 0, bottom: 0 }}>
                      <defs>
                        <linearGradient id="colorRevenue" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="hsl(var(--primary))" stopOpacity={0.3}/>
                          <stop offset="95%" stopColor="hsl(var(--primary))" stopOpacity={0}/>
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="hsl(var(--muted-foreground))" strokeOpacity={0.2} />
                      <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fontSize: 12 }} dy={10} />
                      <YAxis axisLine={false} tickLine={false} tick={{ fontSize: 12 }} tickFormatter={(val) => `₹${val/1000}k`} dx={-10} />
                      <Tooltip contentStyle={{ borderRadius: '8px', border: 'none', boxShadow: '0 4px 12px rgba(0,0,0,0.1)' }} formatter={(val: number) => [`₹${val}`, 'Revenue']} />
                      <Area type="monotone" dataKey="revenue" stroke="hsl(var(--primary))" strokeWidth={3} fillOpacity={1} fill="url(#colorRevenue)" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>

            <Card className="md:col-span-3 shadow-sm border-black/5 dark:border-white/5">
              <CardHeader>
                <CardTitle>Recent Orders</CardTitle>
                <CardDescription>Your latest purchase orders</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="space-y-6">
                  {recentPOs.length > 0 ? recentPOs.map((po: any) => (
                    <div key={po.id} className="flex items-center justify-between">
                      <div className="flex items-center gap-4">
                        <div className={`w-10 h-10 rounded-full flex items-center justify-center ${po.status === 'SENT_TO_VENDOR' ? 'bg-yellow-100 text-yellow-600' : 'bg-primary/10 text-primary'}`}>
                          <ShoppingCart className="w-5 h-5" />
                        </div>
                        <div>
                          <p className="font-semibold text-sm">{po.poNumber}</p>
                          <p className="text-xs text-muted-foreground">{po.status}</p>
                        </div>
                      </div>
                      <div className="text-right">
                        <p className="font-bold text-sm">₹{po.grandTotal}</p>
                        <p className="text-xs text-muted-foreground">Qty: {po.items?.length || 1}</p>
                      </div>
                    </div>
                  )) : (
                    <div className="text-center py-8 text-muted-foreground text-sm">
                      No recent orders found.
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>
        </TabsContent>}

        {hasPermission('vendor_products', 'view') && <TabsContent value="products">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>My Products</CardTitle>
              <Button onClick={() => setIsProductModalOpen(true)}>Submit Product</Button>
            </CardHeader>
            <CardContent>
              {/* Debug text removed in production */}
              <div className="table-scroll-container">
                <DataTable columns={productColumns} data={vendorProducts} />
              </div>
            </CardContent>
          </Card>
        </TabsContent>}

        {hasPermission('purchase_orders', 'view') && <TabsContent value="orders">
          <Card>
            <CardHeader>
              <CardTitle>Purchase Orders</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="table-scroll-container">
                <DataTable columns={poColumns} data={purchaseOrders} />
              </div>
            </CardContent>
          </Card>
        </TabsContent>}
      </Tabs>

      <GlassModal isOpen={isProductModalOpen} onClose={() => setIsProductModalOpen(false)} title="Submit New Product">
        <div className="space-y-4 pt-4">
          <div className="space-y-2">
            <Label>Master Product</Label>
            <Select 
              value={newProduct.productId} 
              onValueChange={val => setNewProduct({...newProduct, productId: val})}
            >
              <SelectTrigger><SelectValue placeholder="Select Product to Supply" /></SelectTrigger>
              <SelectContent>
                {products.map(p => <SelectItem key={p.id} value={p.id}>{p.name} ({p.sku})</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label>Your SKU</Label>
            <Input value={newProduct.vendorSku} onChange={e => setNewProduct({...newProduct, vendorSku: e.target.value})} placeholder="e.g. VEND-PROD-01" />
          </div>
          <div className="space-y-2">
            <Label>Purchase Price (₹)</Label>
            <Input type="number" value={newProduct.purchasePrice} onChange={e => setNewProduct({...newProduct, purchasePrice: parseFloat(e.target.value)})} />
          </div>
          <Button onClick={handleAddProduct} className="w-full">Submit Proposal</Button>
        </div>
      </GlassModal>

      <GlassModal isOpen={isQuoteModalOpen} onClose={() => setIsQuoteModalOpen(false)} title="Submit Sourcing Quote">
        <div className="space-y-4 pt-4">
          <div className="space-y-2">
            <Label>Product Requested</Label>
            <div className="p-2 bg-slate-50 border rounded-md text-sm text-slate-700">
              {quotingProduct && products.find(p => p.id === quotingProduct.productId)?.name}
            </div>
          </div>
          <div className="space-y-2">
            <Label>Your SKU</Label>
            <Input value={quoteDetails.vendorSku} onChange={e => setQuoteDetails({...quoteDetails, vendorSku: e.target.value})} placeholder="e.g. VEND-PROD-01" />
          </div>
          <div className="space-y-2">
            <Label>Proposed Price (₹)</Label>
            <Input type="number" value={quoteDetails.purchasePrice} onChange={e => setQuoteDetails({...quoteDetails, purchasePrice: parseFloat(e.target.value)})} />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-2">
              <Label>Min Order Qty</Label>
              <Input type="number" value={quoteDetails.minimumOrderQuantity} onChange={e => setQuoteDetails({...quoteDetails, minimumOrderQuantity: parseInt(e.target.value)})} />
            </div>
            <div className="space-y-2">
              <Label>Lead Time (Days)</Label>
              <Input type="number" value={quoteDetails.leadTimeDays} onChange={e => setQuoteDetails({...quoteDetails, leadTimeDays: parseInt(e.target.value)})} />
            </div>
          </div>
          <Button onClick={handleQuoteSubmit} className="w-full">Submit Quote to Admin</Button>
        </div>
      </GlassModal>
    </div>
  );
}
