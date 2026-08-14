import { useQuery } from "@tanstack/react-query";
import { useState, useEffect } from "react";
import { motion } from "framer-motion";
import { Users, FolderKanban, MapPin, AlertTriangle, TrendingUp, TrendingDown, Loader2, Route, Receipt, CalendarOff, Clock } from "lucide-react";
import { useMasterData } from "@/contexts/MasterDataContext";


export interface KPICardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  icon: React.ReactNode;
  trend?: { value: number; isPositive: boolean };
  delay?: number;
  isLoading?: boolean;
  color?: string;
  bgColor?: string;
}

export function KPICard({ title, value, subtitle, icon, trend, delay = 0, isLoading, color = "text-primary", bgColor = "bg-primary/10" }: KPICardProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, delay }}
      className="kpi-card"
    >
      <div className="flex items-start justify-between">
        <div className="flex-1">
          <p className="text-sm font-medium text-muted-foreground mb-1">{title}</p>
          {isLoading ? (
            <div className="flex items-center gap-2 h-9">
              <Loader2 className="w-5 h-5 animate-spin text-muted-foreground" />
              <span className="text-sm text-muted-foreground">Loading...</span>
            </div>
          ) : (
            <p className="text-3xl font-display font-bold tracking-tight">{value}</p>
          )}
          {subtitle && (
            <p className="text-sm text-muted-foreground mt-1">{subtitle}</p>
          )}
          {trend && (
            <div
              className={`flex items-center gap-1 mt-2 text-sm font-medium ${
                trend.isPositive ? "text-success" : "text-destructive"
              }`}
            >
              {trend.isPositive ? (
                <TrendingUp className="w-4 h-4" />
              ) : (
                <TrendingDown className="w-4 h-4" />
              )}
              <span>{trend.value}%</span>
            </div>
          )}
        </div>
        <div className={`w-14 h-14 rounded-2xl ${bgColor} flex items-center justify-center ${color} shadow-sm border border-white/5`}>
          {icon}
        </div>
      </div>
    </motion.div>
  );
}

export function KPICards() {
  const { roles, rolePermissions } = useMasterData();
  const userRoleRaw = sessionStorage.getItem("userRole") || "";
  const isGlobalAdmin = sessionStorage.getItem("isGlobalAdmin") === "true";
  const orgId = sessionStorage.getItem("organizationId") || "";
  const userId = sessionStorage.getItem("userId") || "";

  // PERFORMANCE: Use React Query to cache dashboard stats globally.
  // This respects the global 5-minute staleTime so it won't repeatedly fetch
  // if the user rapidly switches between Dashboard and other tabs.
  const { data: statsData, isLoading: loading } = useQuery({
    queryKey: ['dashboard-stats', orgId, userId],
    queryFn: async () => {
      const headers = {
        "Content-Type": "application/json",
        "X-User-Id": userId,
        "X-User-Role": userRoleRaw,
        "X-Organization-Id": orgId,
      };
      const res = await fetch(`/api/ops/dashboard-stats/`, { headers });
      if (!res.ok) return null;
      return res.json();
    },
    refetchInterval: 60 * 1000, // Refetch every 60 seconds to keep Dashboard live
  });

  const stats = statsData || {
    totalEmployees: 0,
    onlineCount: 0,
    siteVisitsToday: 0,
    totalDistanceToday: 0,
    totalAlerts: 0,
    highPriorityAlerts: 0,
    activeProjects: 0,
    delayedProjects: 0,
    pendingExpenses: 0,
    pendingLeaves: 0,
  };

  const { totalEmployees, onlineCount, siteVisitsToday, totalDistanceToday,
          totalAlerts, highPriorityAlerts, activeProjects, delayedProjects,
          pendingExpenses, pendingLeaves } = stats;


  const kpis = [
    {
      title: "Employees Online",
      value: loading ? "—" : `${onlineCount}/${totalEmployees}`,
      subtitle: `${totalEmployees} total registered`,
      icon: <Users className="w-5 h-5" />,
      color: "text-blue-600 dark:text-blue-400",
      bgColor: "bg-blue-500/10",
    },
    {
      title: "Active Projects",
      value: loading ? "—" : activeProjects,
      subtitle: "Live in database",
      icon: <FolderKanban className="w-5 h-5" />,
      color: "text-purple-600 dark:text-purple-400",
      bgColor: "bg-purple-500/10",
    },
    {
      title: "Today's Site Visits",
      value: loading ? "—" : siteVisitsToday,
      subtitle: `${onlineCount} currently active`,
      icon: <MapPin className="w-5 h-5" />,
      color: "text-emerald-600 dark:text-emerald-400",
      bgColor: "bg-emerald-500/10",
    },
    {
      title: "Pending Alerts",
      value: loading ? "—" : totalAlerts,
      subtitle: `${highPriorityAlerts} high priority`,
      icon: <AlertTriangle className="w-5 h-5" />,
      color: totalAlerts > 0 ? "text-rose-600 dark:text-rose-400" : "text-muted-foreground",
      bgColor: totalAlerts > 0 ? "bg-rose-500/10" : "bg-muted",
    },
    {
      title: "Total Distance Today",
      value: loading ? "—" : `${totalDistanceToday} km`,
      subtitle: "Combined team travel",
      icon: <Route className="w-5 h-5" />,
      color: "text-indigo-600 dark:text-indigo-400",
      bgColor: "bg-indigo-500/10",
    },
    {
      title: "Delayed Projects",
      value: loading ? "—" : delayedProjects,
      subtitle: "Requires attention",
      icon: <Clock className="w-5 h-5" />,
      color: delayedProjects > 0 ? "text-amber-600 dark:text-amber-400" : "text-muted-foreground",
      bgColor: delayedProjects > 0 ? "bg-amber-500/10" : "bg-muted",
    },
    {
      title: "Pending Reimbursements",
      value: loading ? "—" : pendingExpenses,
      subtitle: "Awaiting approval",
      icon: <Receipt className="w-5 h-5" />,
      color: "text-teal-600 dark:text-teal-400",
      bgColor: "bg-teal-500/10",
    },
    {
      title: "Pending Leave Requests",
      value: loading ? "—" : pendingLeaves,
      subtitle: "Awaiting approval",
      icon: <CalendarOff className="w-5 h-5" />,
      color: "text-pink-600 dark:text-pink-400",
      bgColor: "bg-pink-500/10",
    },
  ];

  // Duplicate declarations removed (roles, rolePermissions, userRoleRaw, isGlobalAdmin, orgId)

  const isGlobalView = isGlobalAdmin && (!orgId || orgId === "null");
  const isAdmin = isGlobalAdmin || userRoleRaw.toUpperCase() === "ADMIN";
  
  const currentRole = roles.find(r => r.roleCode?.toUpperCase() === userRoleRaw.toUpperCase());
  
  const hasPermission = (kpiTitle: string) => {
    // If SuperAdmin is in Global View, only show the 4 most relevant KPIs
    if (isGlobalView) {
      const globalKpis = ["Employees Online", "Active Projects", "Today's Site Visits", "Pending Alerts"];
      return globalKpis.includes(kpiTitle);
    }

    if (roles.length === 0) return false; // Prevent flicker while roles are loading
    
    // If the role has configured visible KPIs, respect that selection
    if (currentRole && Array.isArray(currentRole.visibleKpis) && currentRole.visibleKpis.length > 0) {
      return currentRole.visibleKpis.includes(kpiTitle);
    }

    // Default fallback for Admin if no custom KPIs are selected: show the core KPIs
    if (isAdmin) {
      const adminDefaultKpis = ["Employees Online", "Active Projects", "Today's Site Visits"];
      const modulesStr = sessionStorage.getItem("modulesEnabled") || "[]";
      try {
        const modules = JSON.parse(modulesStr);
        if (modules.includes("All") || modules.includes("Alerts") || (sessionStorage.getItem("isGlobalAdmin") === "true" && !sessionStorage.getItem("impersonating"))) {
          adminDefaultKpis.push("Pending Alerts");
        }
      } catch(e) {}
      adminDefaultKpis.push("Delayed Projects");
      return adminDefaultKpis.includes(kpiTitle);
    }
    
    if (currentRole && !currentRole.visibleKpis) return true; // Default fallback if field is missing
    return currentRole?.visibleKpis?.includes(kpiTitle) || false;
  };

  const filteredKpis = kpis.filter(kpi => hasPermission(kpi.title));

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
      {filteredKpis.map((kpi, index) => (
        <KPICard key={kpi.title} {...kpi} delay={index * 0.1} isLoading={loading} />
      ))}
    </div>
  );
}
