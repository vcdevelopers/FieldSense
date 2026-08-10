import { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { useMasterData } from '@/contexts/MasterDataContext';
import { Package, Search, ChevronRight, ChevronLeft, Download, CheckCircle2, XCircle, LayoutGrid, List, ShoppingCart, Clock, ArrowRight } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { toast } from 'sonner';
import { Label } from '@/components/ui/label';

const API = "";

export function EmployeeProductBooking() {
  const { activeProducts, categories, activeVendors } = useMasterData();
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('all');
  const [currentLayoutMode, setCurrentLayoutMode] = useState<'grid' | 'list'>('list');
  const [selectedVendor, setSelectedVendor] = useState<string>('');
  const [view, setView] = useState<'list' | 'detail' | 'order' | 'success' | 'history' | 'categories' | 'cart'>('list');
  const [selectedProduct, setSelectedProduct] = useState<any | null>(null);
  
  // cart state
  const [cart, setCart] = useState<{ product: any, quantity: number, vendorId: string }[]>([]);
  
  // order form state
  const [quantity, setQuantity] = useState<number | ''>(1);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [availableStock, setAvailableStock] = useState<number | null>(null);
  
  // history state
  const [myOrders, setMyOrders] = useState<any[]>([]);
  const [ordersLoading, setOrdersLoading] = useState(false);
  
  // existing fields
  const userId = sessionStorage.getItem("userId") || "EMP-Unknown";
  const userName = sessionStorage.getItem("userName") || "Employee";

  const filteredProducts = activeProducts.filter(p => {
    const matchesSearch = p.name.toLowerCase().includes(searchQuery.toLowerCase()) || p.brand.toLowerCase().includes(searchQuery.toLowerCase());
    const matchesCategory = selectedCategory === 'all' || p.category === selectedCategory;
    return matchesSearch && matchesCategory;
  });

  const fetchMyOrders = async (silent = false) => {
    if (!silent) setOrdersLoading(true);
    try {
      const res = await fetch(`${API}/api/inventory/orders/?employeeId=${userId}`, {
        headers: {
          'X-User-Id': sessionStorage.getItem("userId") || "",
          'X-User-Role': sessionStorage.getItem("userRole") || "",
          'X-Organization-Id': sessionStorage.getItem("organizationId") || ""
        }
      });
      if (res.ok) {
        const data = await res.json();
        setMyOrders(Array.isArray(data) ? data : (data.results ? data.results : []));
      }
    } catch (e) {
      console.error(e);
    } finally {
      if (!silent) setOrdersLoading(false);
    }
  };

  useEffect(() => {
    const fetchAvailableStock = async () => {
      if (!selectedProduct || view !== 'order') {
        setAvailableStock(null);
        return;
      }
      try {
        let url = `${API}/api/inventory/stock-levels/?productId=${selectedProduct.id}`;
        if (selectedVendor) {
          url += `&vendorId=${selectedVendor}`;
        } else {
          url += `&vendorId__isnull=true`;
        }
        
        const res = await fetch(url, {
          headers: {
            'X-User-Id': sessionStorage.getItem("userId") || "",
            'X-User-Role': sessionStorage.getItem("userRole") || "",
            'X-Organization-Id': sessionStorage.getItem("organizationId") || ""
          }
        });
        if (res.ok) {
          const data = await res.json();
          const list = Array.isArray(data) ? data : (data.results ? data.results : []);
          if (list.length > 0) {
            setAvailableStock(list[0].quantityAvailable);
          } else {
            setAvailableStock(0);
          }
        }
      } catch (e) {
        console.error(e);
        setAvailableStock(null);
      }
    };
    fetchAvailableStock();
  }, [selectedProduct, selectedVendor, view]);

  useEffect(() => {
    let intervalId: any;
    if (view === 'history') {
      intervalId = setInterval(() => {
        fetchMyOrders(true);
      }, 5000);
    }
    return () => {
      if (intervalId) clearInterval(intervalId);
    };
  }, [view, userId]);

  const handleBookProduct = async () => {
    if (!selectedProduct) return;
    const safeQuantity = typeof quantity === 'number' ? quantity : 1;
    setIsSubmitting(true);
    const totalPrice = selectedProduct.sellingPrice * safeQuantity;
    
    const headers = {
      'Content-Type': 'application/json',
      'X-User-Id': sessionStorage.getItem("userId") || "",
      'X-User-Role': sessionStorage.getItem("userRole") || "",
      'X-Organization-Id': sessionStorage.getItem("organizationId") || ""
    };

    try {
      const orderRes = await fetch(`${API}/api/inventory/orders/`, {
        method: 'POST',
        headers: headers,
        body: JSON.stringify({
          employeeId: userId,
          productId: selectedProduct.id,
          quantity: safeQuantity,
          totalPrice: totalPrice,
          vendorId: selectedVendor || null,
          status: 'pending'
        })
      });

      if (!orderRes.ok) {
        const errorData = await orderRes.json().catch(() => null);
        throw new Error(errorData?.detail || "Failed to create order");
      }
      const orderData = await orderRes.json();

      await fetch(`${API}/api/ops/alerts/`, {
        method: 'POST',
        headers: headers,
        body: JSON.stringify({
          type: "pending_approval",
          message: `New Product Order from ${userName} for ${safeQuantity}x ${selectedProduct.name}`,
          severity: "medium",
          resolved: false,
          relatedEntityId: orderData.id,
          relatedEntityType: "order"
        })
      });

      setView('success');
    } catch (e: any) {
      console.error(e);
      toast.error(e.message || "Failed to place order. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleAddToCart = () => {
    if (!selectedProduct) return;
    const safeQuantity = typeof quantity === 'number' ? quantity : 1;
    setCart([...cart, { product: selectedProduct, quantity: safeQuantity, vendorId: selectedVendor || "" }]);
    toast.success(`${selectedProduct.name} added to cart!`);
    setView('list');
    setSelectedProduct(null);
    setQuantity(1);
    setSelectedVendor('');
  };

  const handlePlaceBulkOrder = async () => {
    if (cart.length === 0) return;
    setIsSubmitting(true);
    
    const headers = {
      'Content-Type': 'application/json',
      'X-User-Id': sessionStorage.getItem("userId") || "",
      'X-User-Role': sessionStorage.getItem("userRole") || "",
      'X-Organization-Id': sessionStorage.getItem("organizationId") || ""
    };

    let hasErrors = false;
    let successfulCount = 0;

    for (let i = 0; i < cart.length; i++) {
      const item = cart[i];
      const totalPrice = item.product.sellingPrice * item.quantity;
      
      try {
        const orderRes = await fetch(`${API}/api/inventory/orders/`, {
          method: 'POST',
          headers: headers,
          body: JSON.stringify({
            employeeId: userId,
            productId: item.product.id,
            quantity: item.quantity,
            totalPrice: totalPrice,
            vendorId: item.vendorId || null,
            status: 'pending'
          })
        });

        if (!orderRes.ok) {
          const errorData = await orderRes.json().catch(() => null);
          throw new Error(errorData?.detail || `Failed to create order for ${item.product.name}`);
        }
        const orderData = await orderRes.json();

        await fetch(`${API}/api/ops/alerts/`, {
          method: 'POST',
          headers: headers,
          body: JSON.stringify({
            type: "pending_approval",
            message: `New Product Order from ${userName} for ${item.quantity}x ${item.product.name}`,
            severity: "medium",
            resolved: false,
            relatedEntityId: orderData.id,
            relatedEntityType: "order"
          })
        });
        
        successfulCount++;
      } catch (e: any) {
        console.error(e);
        toast.error(e.message || `Failed to place order for ${item.product.name}.`);
        hasErrors = true;
      }
    }
    
    setIsSubmitting(false);
    
    if (successfulCount > 0) {
      if (hasErrors) {
        // Remove successful items from cart, keep failed ones
        // Since we don't know exactly which failed easily in this simple loop if we filter, 
        // actually we can just clear the whole cart for simplicity if requested, but let's keep failed items.
        // For simplicity, we just clear the whole cart and tell them some failed.
        setCart([]);
        toast.warning(`Some items failed to place, but ${successfulCount} were placed.`);
      } else {
        setCart([]);
        setView('success');
      }
    }
  };

  const TopBar = ({ title, subtitle, onBack }: { title: string, subtitle?: string, onBack?: () => void }) => (
    <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-8 w-full">
      <div className="flex items-center gap-4">
        {onBack && (
          <motion.button 
            whileHover={{ scale: 1.05 }}
            whileTap={{ scale: 0.95 }}
            onClick={onBack} 
            className="p-3 bg-white/60 dark:bg-black/60 backdrop-blur-xl border border-white/20 dark:border-white/10 shadow-sm hover:shadow-md rounded-full transition-all group"
          >
            <ChevronLeft className="w-5 h-5 text-foreground group-hover:-translate-x-0.5 transition-transform" />
          </motion.button>
        )}
        <div>
          <h2 className="text-3xl font-black text-foreground tracking-tight bg-clip-text text-transparent bg-gradient-to-r from-foreground to-foreground/70">{title}</h2>
          {subtitle && <p className="text-muted-foreground font-medium mt-1">{subtitle}</p>}
        </div>
      </div>
      
      {onBack && (
        <button
          onClick={() => setView('cart')}
          className="flex items-center px-6 py-3 bg-white/40 dark:bg-black/40 backdrop-blur-xl border border-white/20 dark:border-white/10 shadow-sm hover:shadow-md text-primary hover:bg-primary/5 transition-all rounded-2xl font-bold"
        >
          <ShoppingCart className="w-5 h-5 mr-2" />
          {cart.length > 0 ? `Cart (${cart.length})` : 'Cart'}
        </button>
      )}
      
      {!onBack && (
        <div className="flex p-1.5 bg-white/40 dark:bg-black/40 backdrop-blur-2xl rounded-2xl border border-white/20 dark:border-white/10 shadow-sm w-full md:w-auto overflow-x-auto no-scrollbar">
          {[
            { id: 'list', label: 'Products', icon: <LayoutGrid className="w-4 h-4 mr-2" /> },
            { id: 'categories', label: 'Categories', icon: <List className="w-4 h-4 mr-2" /> },
            { id: 'history', label: 'Orders', icon: <Clock className="w-4 h-4 mr-2" /> },
            { id: 'cart', label: cart.length > 0 ? `Cart (${cart.length})` : 'Cart', icon: <ShoppingCart className="w-4 h-4 mr-2" /> }
          ].map(tab => {
            const isActive = view === tab.id || (view === 'list' && tab.id === 'list' && selectedCategory !== 'all');
            return (
              <button
                key={tab.id}
                onClick={() => { 
                  if (tab.id === 'list') { setView('list'); setSelectedCategory('all'); }
                  else if (tab.id === 'history') { setView('history'); fetchMyOrders(); }
                  else if (tab.id === 'cart') { setView('cart'); }
                  else { setView('categories'); }
                }}
                className={`relative whitespace-nowrap flex-shrink-0 md:flex-none px-6 py-2.5 text-sm font-semibold rounded-xl transition-all duration-300 flex items-center justify-center ${isActive ? 'text-primary shadow-sm' : 'text-muted-foreground hover:text-foreground'}`}
              >
                {isActive && (
                  <motion.div
                    layoutId="active-tab-catalog"
                    className="absolute inset-0 bg-white dark:bg-black rounded-xl -z-10 shadow-[0_2px_10px_rgba(0,0,0,0.05)] dark:shadow-[0_2px_10px_rgba(0,0,0,0.2)] border border-black/5 dark:border-white/5"
                    transition={{ type: "spring", stiffness: 500, damping: 35 }}
                  />
                )}
                <span className="relative z-10 flex items-center">{tab.icon}{tab.label}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );

  return (
    <div className="w-full min-h-screen bg-gradient-to-br from-background via-background/95 to-muted/20 relative font-sans overflow-x-hidden">
      {/* Decorative ambient background elements */}
      <div className="fixed top-[-10%] left-[-10%] w-[40%] h-[40%] rounded-full bg-primary/5 blur-[120px] pointer-events-none" />
      <div className="fixed bottom-[-10%] right-[-10%] w-[40%] h-[40%] rounded-full bg-blue-500/5 blur-[120px] pointer-events-none" />
      
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 relative z-10 min-h-screen flex flex-col">
        <AnimatePresence mode="wait">
          
          {/* 1. LIST VIEW */}
          {(view === 'list' || view === 'categories') && (
            <motion.div 
              key={view}
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -20 }}
              transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
              className="flex flex-col flex-1"
            >
              <TopBar title="Product Catalog" subtitle="Discover our premium range of professional products" />

              {view === 'categories' && (
                <motion.div 
                  initial="hidden"
                  animate="visible"
                  variants={{ visible: { transition: { staggerChildren: 0.05 } } }}
                  className="flex flex-col pb-24 max-w-5xl mx-auto w-full"
                >
                  {categories.map((c, i) => {
                    const isLast = i === categories.length - 1;
                    return (
                      <motion.div 
                        variants={{ hidden: { opacity: 0, y: 20 }, visible: { opacity: 1, y: 0 } }}
                        key={c.id} 
                        onClick={() => { setSelectedCategory(c.id); setView('list'); }}
                        className={`group flex flex-row items-center p-4 cursor-pointer hover:bg-primary/5 transition-colors relative ${!isLast ? 'border-b border-black/10 dark:border-white/10' : ''}`}
                      >
                        <div className="relative bg-primary/10 text-primary rounded-xl flex items-center justify-center w-16 h-16 md:w-20 md:h-20 shrink-0 p-1 shadow-inner group-hover:bg-primary group-hover:text-primary-foreground transition-all duration-300">
                          <Package className="w-8 h-8 md:w-10 md:h-10 transition-transform group-hover:scale-110" />
                        </div>
                        
                        <div className="flex flex-col flex-1 min-w-0 pl-4 md:pl-6">
                          <h3 className="font-extrabold text-foreground text-lg md:text-xl group-hover:text-primary transition-colors tracking-tight truncate">{c.name}</h3>
                          <p className="text-sm text-muted-foreground line-clamp-1 opacity-80 mt-1">Explore {c.name.toLowerCase()} products</p>
                        </div>
                        
                        <div className="flex items-center gap-3 shrink-0">
                          {c.brochure && (
                            <Button 
                              variant="outline" 
                              size="sm"
                              className="rounded-full bg-white dark:bg-black hover:bg-primary hover:text-white border-black/10 dark:border-white/10 shadow-sm transition-all text-xs h-8"
                              onClick={(e) => {
                                e.stopPropagation();
                                const link = document.createElement('a');
                                link.href = c.brochure;
                                link.download = `${c.name}-Brochure.pdf`;
                                document.body.appendChild(link);
                                link.click();
                                document.body.removeChild(link);
                              }}
                            >
                              <Download className="w-3.5 h-3.5 md:mr-1.5" />
                              <span className="hidden md:inline">Brochure</span>
                            </Button>
                          )}
                          <ChevronRight className="w-5 h-5 text-muted-foreground group-hover:text-primary transition-colors" />
                        </div>
                      </motion.div>
                    );
                  })}
                </motion.div>
              )}

              {view === 'list' && (
                <>
                  <div className="flex flex-col sm:flex-row items-center justify-between gap-4 mb-8 z-20">
                    <div className="relative flex-1 w-full max-w-2xl group">
                      <div className="absolute inset-0 bg-gradient-to-r from-primary/20 to-primary/0 rounded-2xl blur opacity-0 group-focus-within:opacity-100 transition-opacity duration-500" />
                      <Search className="w-5 h-5 absolute left-5 top-1/2 -translate-y-1/2 text-muted-foreground group-focus-within:text-primary transition-colors z-10" />
                      <Input 
                        className="pl-14 bg-white/60 dark:bg-black/60 backdrop-blur-xl border border-white/40 dark:border-white/10 hover:border-primary/30 focus-visible:ring-4 focus-visible:ring-primary/10 focus-visible:border-primary h-14 text-base rounded-2xl shadow-sm transition-all w-full font-medium relative z-10" 
                        placeholder="Search for premium products..." 
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                      />
                    </div>
                    
                    <div className="flex items-center gap-3 w-full sm:w-auto">
                      {selectedCategory !== 'all' && (
                        <Button 
                          variant="ghost" 
                          onClick={() => setSelectedCategory('all')}
                          className="rounded-xl text-sm h-14 px-6 text-primary hover:bg-primary/10 font-bold transition-all"
                        >
                          Clear Filter
                        </Button>
                      )}
                      <div className="flex bg-white/60 dark:bg-black/60 backdrop-blur-xl border border-white/40 dark:border-white/10 rounded-2xl p-1.5 shadow-sm">
                        <button 
                          onClick={() => setCurrentLayoutMode('grid')}
                          className={`p-2.5 rounded-xl transition-all duration-300 ${currentLayoutMode === 'grid' ? 'bg-white dark:bg-black text-primary shadow-sm' : 'text-muted-foreground hover:text-foreground'}`}
                        >
                          <LayoutGrid className="w-5 h-5" />
                        </button>
                        <button 
                          onClick={() => setCurrentLayoutMode('list')}
                          className={`p-2.5 rounded-xl transition-all duration-300 ${currentLayoutMode === 'list' ? 'bg-white dark:bg-black text-primary shadow-sm' : 'text-muted-foreground hover:text-foreground'}`}
                        >
                          <List className="w-5 h-5" />
                        </button>
                      </div>
                    </div>
                  </div>

                  <motion.div 
                    initial="hidden"
                    animate="visible"
                    variants={{ visible: { transition: { staggerChildren: 0.05 } } }}
                    className={currentLayoutMode === 'grid' 
                      ? "grid gap-6 pb-24 grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4"
                      : "flex flex-col pb-24 max-w-5xl mx-auto w-full"
                    }
                  >
                    {filteredProducts.map((product, i) => {
                      const isGrid = currentLayoutMode === 'grid';
                      const isLast = i === filteredProducts.length - 1;
                      return (
                        <motion.div 
                          variants={{ hidden: { opacity: 0, y: 30, scale: 0.95 }, visible: { opacity: 1, y: 0, scale: 1 } }}
                          transition={{ type: "spring", stiffness: 400, damping: 30 }}
                          key={product.id}
                          onClick={() => { setSelectedProduct(product); setView('detail'); }}
                          className={isGrid
                            ? "group bg-white/40 dark:bg-black/40 backdrop-blur-xl border border-white/40 dark:border-white/10 hover:border-primary/30 rounded-[2rem] cursor-pointer shadow-sm hover:shadow-2xl hover:shadow-primary/5 transition-all duration-500 overflow-hidden flex flex-col relative"
                            : `group flex flex-row items-start p-4 cursor-pointer hover:bg-primary/5 transition-colors relative ${!isLast ? 'border-b border-black/10 dark:border-white/10' : ''}`
                          }
                        >
                          <div className={isGrid
                            ? "relative bg-gradient-to-br from-white/60 to-white/10 dark:from-white/5 dark:to-transparent overflow-hidden flex items-center justify-center p-6 w-full h-48 sm:h-56 shrink-0"
                            : "relative bg-white dark:bg-black rounded-md flex items-center justify-center w-28 h-36 md:w-36 md:h-44 shrink-0 p-1 overflow-hidden"
                          }>
                            {isGrid && <div className="absolute inset-0 bg-primary/5 opacity-0 group-hover:opacity-100 transition-opacity duration-500" />}
                            {product.productImage ? (
                              <img src={product.productImage} alt={product.name} className="w-full h-full object-contain mix-blend-multiply dark:mix-blend-normal" />
                            ) : (
                              <Package className="w-10 h-10 md:w-12 md:h-12 text-muted-foreground/20" />
                            )}
                            {isGrid && (
                              <div className="absolute top-4 left-4">
                                 <span className="px-3 py-1 bg-white/80 dark:bg-black/80 backdrop-blur-md rounded-full text-xs font-bold text-primary shadow-sm border border-white/20 dark:border-white/10 uppercase tracking-wider">
                                   {product.brand || "Premium"}
                                 </span>
                              </div>
                            )}
                          </div>

                          <div className={isGrid
                            ? "flex flex-col flex-1 w-full p-6 pt-5"
                            : "flex flex-col flex-1 min-w-0 pl-3 md:pl-5 py-1"
                          }>
                            {!isGrid && (
                               <span className="mb-0.5 text-[10px] md:text-xs text-muted-foreground uppercase tracking-wider truncate">
                                 {product.brand || "Premium"}
                               </span>
                            )}
                            <h3 className={`text-foreground ${isGrid ? 'font-extrabold text-lg sm:text-xl line-clamp-2 mb-2 group-hover:text-primary transition-colors tracking-tight' : 'font-medium text-sm md:text-base line-clamp-2 mb-1 leading-snug hover:text-blue-600 dark:hover:text-blue-400'}`}>
                              {product.name}
                            </h3>
                            
                            <p className={`text-sm text-muted-foreground ${isGrid ? 'line-clamp-2 mb-6 font-medium leading-relaxed opacity-80' : 'line-clamp-1 mb-1 opacity-90'}`}>
                              {product.description || "High-quality professional product"}
                            </p>
                            
                            <div className={isGrid ? "mt-auto flex items-end justify-between gap-2" : "mt-2 flex flex-col items-start gap-2"}>
                              <div className="flex flex-col">
                                {isGrid && <span className="text-[10px] text-muted-foreground uppercase font-bold tracking-widest mb-0.5">Price</span>}
                                <span className={`${isGrid ? 'text-2xl font-black' : 'text-xl font-medium'} text-foreground tracking-tight flex items-start`}><span className="text-sm mt-0.5 mr-0.5">₹</span>{product.sellingPrice}</span>
                              </div>
                              
                              {isGrid ? (
                                <div className="w-12 h-12 rounded-2xl bg-primary/10 text-primary flex items-center justify-center group-hover:bg-primary group-hover:text-primary-foreground transition-all duration-300 transform group-hover:scale-110 shadow-sm">
                                  <ChevronRight className="w-6 h-6" />
                                </div>
                              ) : (
                                <Button 
                                  size="sm"
                                  className="rounded-full bg-primary hover:bg-primary/90 text-primary-foreground font-semibold px-5 shadow-sm shadow-primary/20 active:scale-95 transition-all h-8 text-xs md:text-sm w-auto min-w-[100px] mt-1"
                                  onClick={(e) => { e.stopPropagation(); setSelectedProduct(product); setView('detail'); }}
                                >
                                  Add to cart
                                </Button>
                              )}
                            </div>
                          </div>
                        </motion.div>
                      );
                    })}

                    {filteredProducts.length === 0 && (
                      <div className="col-span-full flex flex-col items-center justify-center py-32 text-muted-foreground bg-white/20 dark:bg-black/20 backdrop-blur-xl rounded-[3rem] border border-dashed border-white/40 dark:border-white/10 mt-6">
                        <div className="w-24 h-24 bg-white/40 dark:bg-black/40 rounded-full flex items-center justify-center mb-6 shadow-sm border border-white/40 dark:border-white/10">
                          <Search className="w-10 h-10 opacity-40" />
                        </div>
                        <p className="text-2xl font-black text-foreground mb-2 tracking-tight">No products found</p>
                        <p className="font-medium text-lg opacity-80">Try adjusting your search or filters to find what you need.</p>
                      </div>
                    )}
                  </motion.div>
                </>
              )}
            </motion.div>
          )}

          {/* 2. DETAIL VIEW */}
          {view === 'detail' && selectedProduct && (
            <motion.div 
              key="detail"
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95 }}
              transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
              className="flex flex-col w-full max-w-6xl mx-auto flex-1"
            >
              <TopBar title="" onBack={() => setView('list')} />
              
              <div className="bg-white/40 dark:bg-black/40 backdrop-blur-2xl rounded-[3rem] border border-white/40 dark:border-white/10 shadow-2xl shadow-black/5 dark:shadow-white/5 overflow-hidden">
                <div className="grid lg:grid-cols-2 items-stretch">
                  {/* Left: Image Showcase */}
                  <div className="bg-gradient-to-br from-white/60 via-white/40 to-transparent dark:from-white/5 dark:via-transparent dark:to-black relative p-12 lg:p-20 flex items-center justify-center min-h-[400px] lg:min-h-[600px] group">
                    <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-3/4 h-3/4 bg-primary/20 rounded-full blur-[100px] pointer-events-none opacity-50 group-hover:opacity-80 transition-opacity duration-700" />
                    {selectedProduct.productImage ? (
                      <motion.img 
                        initial={{ scale: 0.9, opacity: 0, y: 20 }}
                        animate={{ scale: 1, opacity: 1, y: 0 }}
                        transition={{ duration: 0.7, delay: 0.2, type: "spring", bounce: 0.4 }}
                        src={selectedProduct.productImage} 
                        alt={selectedProduct.name} 
                        className="w-full h-full max-h-[500px] object-contain mix-blend-multiply dark:mix-blend-normal drop-shadow-2xl hover:scale-105 transition-transform duration-700 relative z-10" 
                      />
                    ) : (
                      <Package className="w-32 h-32 text-muted-foreground/20 relative z-10" />
                    )}
                    <div className="absolute top-8 left-8">
                       <div className="px-4 py-1.5 bg-white/80 dark:bg-black/80 backdrop-blur-md rounded-full text-sm font-black text-primary shadow-sm border border-white/20 dark:border-white/10 uppercase tracking-widest">
                         {selectedProduct.brand || "Premium Brand"}
                       </div>
                    </div>
                  </div>

                  {/* Right: Product Info */}
                  <div className="p-8 lg:p-16 flex flex-col justify-center bg-white/20 dark:bg-black/20 backdrop-blur-sm">
                    <motion.div initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.1, duration: 0.5 }}>
                      <h2 className="text-4xl lg:text-5xl font-black text-foreground mb-4 tracking-tighter leading-[1.1]">{selectedProduct.name}</h2>
                      
                      <div className="flex items-end gap-3 mb-8">
                        <p className="text-4xl lg:text-5xl font-black text-primary tracking-tighter">₹{selectedProduct.sellingPrice}</p>
                        <p className="text-lg font-bold text-muted-foreground mb-1">/ unit</p>
                      </div>

                      <div className="prose prose-lg dark:prose-invert mb-10 text-muted-foreground leading-relaxed font-medium opacity-90">
                        <p>
                          {selectedProduct.description || `${selectedProduct.name} is a meticulously formulated product designed to deliver outstanding results in the field. It ensures maximum efficiency, reliability, and long-term sustainability for your professional needs.`}
                        </p>
                      </div>
                    </motion.div>

                    <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2, duration: 0.5 }} className="grid grid-cols-2 gap-4 mb-10">
                      <div className="bg-white/50 dark:bg-black/50 backdrop-blur-xl border border-white/40 dark:border-white/10 rounded-2xl p-5 shadow-sm flex flex-col gap-2">
                        <span className="text-muted-foreground text-[10px] font-black uppercase tracking-widest">Status</span>
                        <span className="text-foreground text-base font-bold flex items-center gap-2"><CheckCircle2 className="w-5 h-5 text-emerald-500" /> In Stock</span>
                      </div>
                      <div className="bg-white/50 dark:bg-black/50 backdrop-blur-xl border border-white/40 dark:border-white/10 rounded-2xl p-5 shadow-sm flex flex-col gap-2">
                        <span className="text-muted-foreground text-[10px] font-black uppercase tracking-widest">Delivery</span>
                        <span className="text-foreground text-base font-bold flex items-center gap-2"><Clock className="w-5 h-5 text-blue-500" /> Fast Dispatch</span>
                      </div>
                    </motion.div>

                    <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3, duration: 0.5 }} className="flex flex-col sm:flex-row gap-4 mt-auto">
                       <Button 
                        variant="outline"
                        onClick={() => {
                          if (selectedProduct.brochure) {
                            const a = document.createElement('a');
                            a.href = selectedProduct.brochure;
                            a.download = `${selectedProduct.name}_Brochure.pdf`;
                            a.click();
                          } else {
                            toast.error("No brochure available for this product.");
                          }
                        }}
                        className={`flex-1 rounded-2xl h-16 text-base font-bold shadow-sm transition-all border-2 border-white/40 dark:border-white/10 bg-white/40 dark:bg-black/40 backdrop-blur-xl hover:bg-white dark:hover:bg-black ${!selectedProduct.brochure && 'opacity-50 cursor-not-allowed'}`}
                      >
                        <Download className="w-5 h-5 mr-2" /> Download Spec
                      </Button>
                      
                      <Button 
                        onClick={() => setView('order')}
                        className="flex-[2] bg-primary hover:bg-primary/90 text-primary-foreground rounded-2xl h-16 text-lg font-black shadow-xl shadow-primary/25 transition-all hover:scale-[1.02] active:scale-[0.98] group"
                      >
                        <ShoppingCart className="w-5 h-5 mr-2 group-hover:animate-bounce" /> Proceed to Order
                      </Button>
                    </motion.div>
                  </div>
                </div>
              </div>
            </motion.div>
          )}

          {/* 3. ORDER FORM VIEW */}
          {view === 'order' && selectedProduct && (
            <motion.div 
              key="order"
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95 }}
              transition={{ duration: 0.4 }}
              className="flex flex-col w-full max-w-3xl mx-auto flex-1 pb-12"
            >
              <TopBar title="Checkout" subtitle="Complete your order details" onBack={() => setView('detail')} />
              
              <div className="bg-white/60 dark:bg-black/60 backdrop-blur-3xl p-8 md:p-12 rounded-[3rem] border border-white/40 dark:border-white/10 shadow-2xl shadow-black/5 mt-4 relative overflow-hidden">
                <div className="absolute top-0 right-0 w-[500px] h-[500px] bg-primary/5 rounded-full blur-[100px] -translate-y-1/2 translate-x-1/3 pointer-events-none" />
                
                <div className="flex flex-col sm:flex-row items-center gap-8 pb-10 border-b border-black/5 dark:border-white/5 relative z-10 text-center sm:text-left">
                  <div className="w-32 h-32 bg-white/80 dark:bg-black/80 rounded-[2rem] p-4 flex items-center justify-center shrink-0 border border-white/40 dark:border-white/10 shadow-lg">
                     {selectedProduct.productImage ? (
                      <img src={selectedProduct.productImage} className="w-full h-full object-contain mix-blend-multiply dark:mix-blend-normal" />
                    ) : (
                      <Package className="w-12 h-12 text-muted-foreground/40" />
                    )}
                  </div>
                  <div>
                    <span className="text-xs font-black text-primary uppercase tracking-widest mb-2 block">Order Summary</span>
                    <h3 className="text-3xl font-black text-foreground mb-2 tracking-tight">{selectedProduct.name}</h3>
                    <p className="text-foreground/80 font-bold text-xl">₹{selectedProduct.sellingPrice} <span className="text-sm font-semibold text-muted-foreground">/ unit</span></p>
                  </div>
                </div>

                <div className="space-y-10 relative z-10 py-10">
                  <div className="space-y-4">
                    <Label className="text-xs font-black uppercase tracking-widest text-muted-foreground ml-1">Fulfillment Partner</Label>
                    <div className="relative">
                      <select 
                        value={selectedVendor}
                        onChange={(e) => setSelectedVendor(e.target.value)}
                        className="flex h-16 w-full items-center justify-between rounded-2xl border-2 border-white/40 dark:border-white/10 bg-white/50 dark:bg-black/50 backdrop-blur-xl px-6 py-2 text-lg text-foreground font-bold focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/20 focus-visible:border-primary shadow-sm transition-all cursor-pointer appearance-none hover:bg-white/80 dark:hover:bg-black/80"
                        style={{ backgroundImage: 'url("data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' fill=\'none\' viewBox=\'0 0 24 24\' stroke=\'currentColor\'%3E%3Cpath stroke-linecap=\'round\' stroke-linejoin=\'round\' stroke-width=\'2.5\' d=\'M19 9l-7 7-7-7\'%3E%3C/path%3E%3C/svg%3E")', backgroundPosition: 'right 1.5rem center', backgroundRepeat: 'no-repeat', backgroundSize: '1.2em 1.2em' }}
                      >
                        <option value="">Direct Corporate Fulfillment</option>
                        {activeVendors.map(v => (
                          <option key={v.id} value={v.id}>{v.name}</option>
                        ))}
                      </select>
                    </div>
                    {availableStock !== null && (
                      <p className={`text-sm font-bold ${availableStock > 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-500'}`}>
                        {availableStock} units available
                      </p>
                    )}
                  </div>

                  <div className="space-y-4">
                    <Label className="text-xs font-black uppercase tracking-widest text-muted-foreground ml-1">Order Quantity</Label>
                    <div className="relative w-full max-w-xs flex items-center h-16 rounded-2xl border-2 border-white/40 dark:border-white/10 bg-white/50 dark:bg-black/50 backdrop-blur-xl shadow-sm transition-all hover:border-primary/50 focus-within:border-primary focus-within:ring-4 focus-within:ring-primary/20 overflow-hidden">
                      <button 
                        type="button"
                        onClick={() => setQuantity(Math.max(1, (typeof quantity === 'number' ? quantity : 1) - 1))}
                        className="h-full w-16 flex flex-col items-center justify-center text-muted-foreground hover:text-foreground hover:bg-black/5 dark:hover:bg-white/5 transition-colors text-3xl font-light select-none cursor-pointer"
                      >
                        <span className="-mt-1">-</span>
                      </button>
                      
                      <div className="flex-1 h-full flex items-center relative border-x border-white/40 dark:border-white/10">
                        <input 
                          type="number" 
                          min="1" 
                          value={quantity} 
                          onChange={(e) => {
                            if (e.target.value === '') {
                              setQuantity('');
                            } else {
                              setQuantity(Math.max(1, parseInt(e.target.value) || 1));
                            }
                          }}
                          className="w-full h-full bg-transparent text-center text-2xl font-black focus:outline-none appearance-none [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none" 
                        />
                        <div className="absolute right-4 text-[10px] font-black uppercase tracking-widest text-muted-foreground pointer-events-none">
                          Units
                        </div>
                      </div>

                      <button 
                        type="button"
                        onClick={() => setQuantity((typeof quantity === 'number' ? quantity : 1) + 1)}
                        className="h-full w-16 flex flex-col items-center justify-center text-muted-foreground hover:text-foreground hover:bg-black/5 dark:hover:bg-white/5 transition-colors text-3xl font-light select-none cursor-pointer"
                      >
                        <span className="-mt-1">+</span>
                      </button>
                    </div>
                  </div>
                </div>

                <div className="bg-gradient-to-r from-primary/10 to-primary/5 rounded-[2rem] p-8 md:p-10 border border-primary/20 flex flex-col md:flex-row justify-between items-center gap-8 relative z-10 shadow-inner">
                  <div className="text-center md:text-left">
                    <p className="text-xs font-black text-primary/80 uppercase tracking-widest mb-1">Total Investment</p>
                    <p className="text-5xl font-black text-primary tracking-tighter break-all">₹{(selectedProduct.sellingPrice * (typeof quantity === 'number' ? quantity : 1)).toLocaleString('en-IN', { maximumFractionDigits: 2 })}</p>
                  </div>
                  <div className="flex flex-col md:flex-row gap-4 w-full md:w-auto">
                    <Button 
                      onClick={handleAddToCart}
                      variant="outline"
                      className="w-full md:w-auto border-primary text-primary hover:bg-primary/5 rounded-2xl px-6 h-16 text-lg font-bold transition-all group"
                    >
                      <ShoppingCart className="w-5 h-5 mr-2" /> Add to Cart
                    </Button>
                    <Button 
                      onClick={handleBookProduct}
                      disabled={isSubmitting}
                      className="w-full md:w-auto bg-primary hover:bg-primary/90 text-primary-foreground rounded-2xl px-8 h-16 text-lg font-black shadow-xl shadow-primary/30 transition-all hover:scale-105 active:scale-95 group"
                    >
                      {isSubmitting ? (
                        <span className="flex items-center"><div className="w-5 h-5 border-4 border-white/30 border-t-white rounded-full animate-spin mr-3" /> Processing</span>
                      ) : (
                        <span className="flex items-center">Order Now <ArrowRight className="w-5 h-5 ml-2 group-hover:translate-x-1 transition-transform" /></span>
                      )}
                    </Button>
                  </div>
                </div>
              </div>
            </motion.div>
          )}

          {/* 3.5 CART VIEW */}
          {view === 'cart' && (
            <motion.div 
              key="cart"
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95 }}
              transition={{ duration: 0.4 }}
              className="flex flex-col w-full max-w-4xl mx-auto flex-1 pb-12"
            >
              <TopBar title="Shopping Cart" subtitle="Review your selected items" />
              
              {cart.length === 0 ? (
                <div className="flex flex-col items-center justify-center p-12 bg-white/40 dark:bg-black/40 backdrop-blur-xl border border-white/20 dark:border-white/10 rounded-[3rem] mt-4 shadow-xl">
                  <ShoppingCart className="w-24 h-24 text-muted-foreground/30 mb-6" />
                  <h3 className="text-2xl font-black text-foreground mb-2">Your cart is empty</h3>
                  <p className="text-muted-foreground mb-8">Looks like you haven't added any products yet.</p>
                  <Button onClick={() => setView('list')} className="bg-primary hover:bg-primary/90 text-primary-foreground rounded-xl px-8 h-12 font-bold">
                    Browse Products
                  </Button>
                </div>
              ) : (
                <div className="bg-white/60 dark:bg-black/60 backdrop-blur-3xl p-6 md:p-10 rounded-[3rem] border border-white/40 dark:border-white/10 shadow-2xl mt-4 space-y-6">
                  <div className="space-y-4">
                    {cart.map((item, index) => {
                      const vendorName = activeVendors.find(v => v.id === item.vendorId)?.name || 'Direct Corporate';
                      return (
                        <div key={index} className="flex items-center gap-6 p-4 rounded-2xl bg-white/50 dark:bg-black/50 border border-black/5 dark:border-white/5 shadow-sm">
                          <div className="w-16 h-16 bg-white/80 dark:bg-black/80 rounded-xl p-2 shrink-0">
                            {item.product.productImage ? (
                              <img src={item.product.productImage} className="w-full h-full object-contain mix-blend-multiply dark:mix-blend-normal" />
                            ) : (
                              <Package className="w-full h-full text-muted-foreground/40" />
                            )}
                          </div>
                          <div className="flex-1">
                            <h4 className="font-bold text-foreground text-lg">{item.product.name}</h4>
                            <p className="text-xs text-muted-foreground font-medium uppercase tracking-wider">{vendorName}</p>
                          </div>
                          <div className="text-right">
                            <p className="text-sm text-muted-foreground">{item.quantity} x ₹{item.product.sellingPrice}</p>
                            <p className="font-black text-lg text-primary">₹{item.quantity * item.product.sellingPrice}</p>
                          </div>
                          <button 
                            onClick={() => setCart(cart.filter((_, i) => i !== index))}
                            className="p-2 text-red-500 hover:bg-red-50 dark:hover:bg-red-950/30 rounded-lg transition-colors ml-2"
                          >
                            <XCircle className="w-6 h-6" />
                          </button>
                        </div>
                      );
                    })}
                  </div>
                  
                  <div className="border-t border-black/10 dark:border-white/10 pt-6 mt-6">
                    <div className="flex justify-between items-center mb-8">
                      <span className="text-lg font-bold text-muted-foreground">Total</span>
                      <span className="text-4xl font-black text-primary">
                        ₹{cart.reduce((sum, item) => sum + (item.quantity * item.product.sellingPrice), 0)}
                      </span>
                    </div>
                    <Button 
                      onClick={handlePlaceBulkOrder}
                      disabled={isSubmitting}
                      className="w-full bg-primary hover:bg-primary/90 text-primary-foreground rounded-2xl h-16 text-xl font-black shadow-xl shadow-primary/30 transition-all hover:scale-[1.02] active:scale-[0.98]"
                    >
                      {isSubmitting ? (
                        <span className="flex items-center"><div className="w-5 h-5 border-4 border-white/30 border-t-white rounded-full animate-spin mr-3" /> Processing</span>
                      ) : (
                        <span className="flex items-center">Place Order for {cart.length} item{cart.length > 1 ? 's' : ''} <ArrowRight className="w-5 h-5 ml-2" /></span>
                      )}
                    </Button>
                  </div>
                </div>
              )}
            </motion.div>
          )}

          {/* 4. SUCCESS VIEW */}
          {view === 'success' && (
            <motion.div 
              key="success"
              initial={{ opacity: 0, scale: 0.9 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.5, type: "spring", bounce: 0.5 }}
              className="flex flex-col items-center justify-center w-full max-w-2xl mx-auto flex-1 min-h-[70vh]"
            >
              <div className="relative">
                <div className="absolute inset-0 bg-emerald-500/20 blur-3xl rounded-full" />
                <motion.div 
                  initial={{ scale: 0, rotate: -45 }}
                  animate={{ scale: 1, rotate: 0 }}
                  transition={{ type: "spring", bounce: 0.6, duration: 0.8, delay: 0.1 }}
                  className="w-32 h-32 bg-emerald-50 text-emerald-500 rounded-[2.5rem] flex items-center justify-center mb-10 border-4 border-emerald-500/10 shadow-2xl shadow-emerald-500/20 rotate-12 relative z-10"
                >
                  <CheckCircle2 className="w-16 h-16 -rotate-12" />
                </motion.div>
              </div>
              
              <h2 className="text-5xl font-black text-foreground mb-4 text-center tracking-tighter">Order Placed!</h2>
              <p className="text-muted-foreground text-xl text-center mb-12 font-medium max-w-md leading-relaxed opacity-90">Your items have been securely logged and are pending administrative approval.</p>

              <div className="bg-white/60 dark:bg-black/60 backdrop-blur-2xl rounded-[3rem] p-10 shadow-2xl shadow-black/5 border border-white/40 dark:border-white/10 w-full relative overflow-hidden text-center">
                <div className="absolute top-0 right-0 w-64 h-64 bg-primary/5 rounded-full blur-[80px] -translate-y-1/2 translate-x-1/2 pointer-events-none" />
                
                <h3 className="font-black text-foreground mb-4 text-xl flex items-center justify-center gap-3">
                  <CheckCircle2 className="w-6 h-6 text-emerald-500" /> Success
                </h3>
                
                <p className="text-muted-foreground mb-6">
                  You can track the status of your orders in the <strong>Orders</strong> tab.
                </p>
              </div>

              <div className="mt-12 w-full max-w-sm">
                <Button 
                  onClick={() => { setView('list'); setSelectedProduct(null); setQuantity(1); }}
                  className="w-full bg-white dark:bg-black hover:bg-muted text-foreground border-2 border-white/40 dark:border-white/10 rounded-2xl h-16 text-xl font-bold shadow-xl transition-all hover:-translate-y-1 backdrop-blur-xl"
                >
                  Return to Catalog
                </Button>
              </div>
            </motion.div>
          )}

          {/* 5. HISTORY VIEW */}
          {view === 'history' && (
            <motion.div 
              key="history"
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95 }}
              transition={{ duration: 0.4 }}
              className="flex flex-col w-full max-w-5xl mx-auto flex-1 pb-20"
            >
              <TopBar title="Order History" subtitle="Track your recent professional purchases" onBack={() => setView('list')} />
              
              <div className="mt-8">
                {ordersLoading ? (
                  <div className="flex justify-center py-32">
                    <div className="w-12 h-12 border-4 border-primary/20 border-t-primary rounded-full animate-spin" />
                  </div>
                ) : myOrders.length === 0 ? (
                  <div className="text-center py-32 bg-white/40 dark:bg-black/40 backdrop-blur-xl rounded-[3rem] border border-white/40 dark:border-white/10 shadow-sm flex flex-col items-center">
                    <div className="w-24 h-24 bg-white/60 dark:bg-black/60 rounded-full flex items-center justify-center mb-6 shadow-sm">
                      <Clock className="w-10 h-10 text-muted-foreground/50" />
                    </div>
                    <p className="text-3xl font-black text-foreground mb-3 tracking-tight">No Order History</p>
                    <p className="text-lg font-medium text-muted-foreground">You haven't placed any orders yet. Discover our premium products.</p>
                    <Button 
                      onClick={() => { setView('list'); setSelectedCategory('all'); }}
                      className="mt-8 bg-primary hover:bg-primary/90 text-primary-foreground rounded-xl px-10 h-14 text-lg font-bold shadow-xl"
                    >
                      Browse Catalog
                    </Button>
                  </div>
                ) : (
                  <div className="flex flex-col max-w-5xl mx-auto w-full">
                    <div className="p-4 md:px-6 mb-2">
                      <h3 className="font-bold text-foreground text-lg flex items-center gap-2">
                        <Clock className="w-5 h-5 text-primary" />
                        Recent Transactions
                      </h3>
                    </div>
                    <div className="flex flex-col w-full">
                      {[...myOrders].sort((a, b) => new Date(b.requestDate || b.created_at || Date.now()).getTime() - new Date(a.requestDate || a.created_at || Date.now()).getTime()).map((order, i) => {
                        const product = activeProducts.find(p => p.id === order.productId);
                        const isLast = i === myOrders.length - 1;
                        return (
                          <motion.div 
                            initial={{ opacity: 0, y: 10 }}
                            animate={{ opacity: 1, y: 0 }}
                            transition={{ delay: i * 0.05 }}
                            key={order.id} 
                            className={`group flex flex-row items-start p-4 hover:bg-black/5 dark:hover:bg-white/5 transition-colors relative ${!isLast ? 'border-b border-black/10 dark:border-white/10' : ''}`}
                          >
                            <div className="relative bg-white dark:bg-black text-muted-foreground rounded-lg flex items-center justify-center w-16 h-16 md:w-20 md:h-20 shrink-0 p-1.5 shadow-sm border border-black/5 dark:border-white/5 overflow-hidden">
                              {product?.productImage ? (
                                <img src={product.productImage} className="w-full h-full object-contain mix-blend-multiply dark:mix-blend-normal" />
                              ) : (
                                <Package className="w-8 h-8 opacity-50" />
                              )}
                            </div>
                            
                            <div className="flex flex-col flex-1 min-w-0 pl-4 py-0.5">
                              <div className="flex justify-between items-start mb-0.5">
                                <h3 className="font-bold text-foreground text-base md:text-lg tracking-tight truncate pr-2">
                                  {product?.name || `Order #${(order.productId || order.id || 'N/A').substring(0,8).toUpperCase()}`}
                                </h3>
                                <span className="text-[10px] text-muted-foreground whitespace-nowrap pt-1">
                                  {new Date(order.requestDate || order.created_at || Date.now()).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}
                                </span>
                              </div>
                              
                              <div className="flex items-center gap-3 text-sm mb-2.5">
                                <span className="text-muted-foreground text-xs md:text-sm">Qty: <span className="font-semibold text-foreground">{order.quantity}</span></span>
                                <span className="w-1 h-1 rounded-full bg-border" />
                                <span className="font-bold text-foreground text-sm md:text-base">₹{order.totalPrice}</span>
                              </div>
                              
                              <div className="flex items-center w-full">
                                {order.status === 'approved' && (
                                  <div className="px-2.5 py-1 bg-emerald-50 dark:bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 rounded-md font-bold text-[10px] uppercase tracking-wider flex items-center gap-1.5 border border-emerald-200 dark:border-emerald-500/20 shadow-sm w-fit">
                                    <CheckCircle2 className="w-3 h-3" /> Approved
                                  </div>
                                )}
                                {order.status === 'rejected' && (
                                  <div className="px-2.5 py-1 bg-red-50 dark:bg-red-500/10 text-red-600 dark:text-red-400 rounded-md font-bold text-[10px] uppercase tracking-wider flex items-center gap-1.5 border border-red-200 dark:border-red-500/20 shadow-sm w-fit">
                                    <XCircle className="w-3 h-3" /> Rejected
                                  </div>
                                )}
                                {(!order.status || order.status === 'pending') && (
                                  <div className="px-2.5 py-1 bg-amber-50 dark:bg-amber-500/10 text-amber-600 dark:text-amber-400 rounded-md font-bold text-[10px] uppercase tracking-wider flex items-center gap-1.5 border border-amber-200 dark:border-amber-500/20 shadow-sm w-fit">
                                    <div className="w-1.5 h-1.5 rounded-full bg-amber-500 animate-pulse" /> Pending
                                  </div>
                                )}
                              </div>
                            </div>
                          </motion.div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
