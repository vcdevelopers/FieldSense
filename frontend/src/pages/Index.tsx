import { useState, useEffect, lazy, Suspense } from "react";
import { Loader2 } from "lucide-react";
import { TopNavigation } from "@/components/layout/TopNavigation";
import { BottomNavigation } from "@/components/layout/BottomNavigation";
import { KPICards } from "@/components/layout/KPICards";
import { MasterDataProvider } from "@/contexts/MasterDataContext";
import { useAuth } from "@/contexts/AuthContext";
// AnimatePresence & motion are already in a separate 'motion' chunk — safe to import eagerly
import { motion, AnimatePresence } from "framer-motion";

// ─────────────────────────────────────────────────────────────────
// PERFORMANCE: All tab content is lazy-loaded — only the JS chunk
// for the active tab is downloaded, dramatically reducing the
// initial bundle size (main bundle was 839 KB; this reduces it).
//
// Tabs NOT lazy-loaded (intentionally eager):
//   • TopNavigation / BottomNavigation / KPICards — always visible
//
// Lazy-loaded (downloaded on first navigation to that tab):
//   • Every content tab below
// ─────────────────────────────────────────────────────────────────

// Admin tabs
const AdminDashboard = lazy(() =>
  import("@/components/admin/AdminDashboard").then(m => ({ default: m.AdminDashboard })));
const AdminOrdersTab = lazy(() =>
  import("@/components/admin/AdminOrdersTab").then(m => ({ default: m.AdminOrdersTab })));

// Employee tabs
const EmployeeDashboard = lazy(() =>
  import("@/components/employee/EmployeeDashboard").then(m => ({ default: m.EmployeeDashboard })));
const EmployeeProductBooking = lazy(() =>
  import("@/components/employee/EmployeeProductBooking").then(m => ({ default: m.EmployeeProductBooking })));

// Regional Manager tabs
const RMDashboard = lazy(() => import("@/components/regional-manager/RMDashboard"));
const RMTeamManagement = lazy(() => import("@/components/regional-manager/RMTeamManagement"));
const RMTerritory = lazy(() => import("@/components/regional-manager/RMTerritory"));
const RMDistributors = lazy(() => import("@/components/regional-manager/RMDistributors"));

// Tracking tabs (heavy — Leaflet maps, realtime data)
const AdminLiveTracking = lazy(() =>
  import("@/components/tracking/AdminLiveTracking").then(m => ({ default: m.AdminLiveTracking })));
const LiveTrackingMap = lazy(() =>
  import("@/components/tracking/LiveTrackingMap").then(m => ({ default: m.LiveTrackingMap })));

// Misc lightweight tabs
const AlertsTab = lazy(() =>
  import("@/components/tabs/AlertsTab").then(m => ({ default: m.AlertsTab })));
const ApprovalsTab = lazy(() =>
  import("@/components/tabs/ApprovalsTab").then(m => ({ default: m.ApprovalsTab })));
const ProfileTab = lazy(() =>
  import("@/components/tabs/ProfileTab").then(m => ({ default: m.ProfileTab })));
const PermissionsTab = lazy(() =>
  import("@/components/tabs/PermissionsTab").then(m => ({ default: m.PermissionsTab })));
const OrganizationDetailsTab = lazy(() =>
  import("@/components/tabs/OrganizationDetailsTab").then(m => ({ default: m.OrganizationDetailsTab })));
const SuperAdminSitesTab = lazy(() =>
  import("@/components/tabs/SuperAdminSitesTab").then(m => ({ default: m.SuperAdminSitesTab })));
const SuperAdminModulesTab = lazy(() =>
  import("@/components/tabs/SuperAdminModulesTab").then(m => ({ default: m.SuperAdminModulesTab })));
const EmployeePortalTab = lazy(() =>
  import("@/components/tabs/EmployeePortalTab").then(m => ({ default: m.EmployeePortalTab })));
const DocumentsTab = lazy(() =>
  import("@/components/tabs/DocumentsTab").then(m => ({ default: m.DocumentsTab })));
const ProjectsTab = lazy(() =>
  import("@/components/tabs/ProjectsTab").then(m => ({ default: m.ProjectsTab })));
const VendorPortalTab = lazy(() => import("@/components/tabs/VendorPortalTab"));

// PERFORMANCE: Heavy tabs — lazy-loaded, only downloaded when first navigated to.
// MasterSetupTab=226KB, InventoryManagementTab=~38KB, MeetingsTab=94KB, etc.
const MasterSetupTab = lazy(() =>
  import("@/components/tabs/MasterSetupTab").then(m => ({ default: m.MasterSetupTab })));
const InventoryManagementTab = lazy(() => import("@/components/tabs/InventoryManagementTab"));
const DailyTrackingTab = lazy(() =>
  import("@/components/tabs/DailyTrackingTab").then(m => ({ default: m.DailyTrackingTab })));
const MeetingsTab = lazy(() =>
  import("@/components/tabs/MeetingsTab").then(m => ({ default: m.MeetingsTab })));
const SalesExecutiveTab = lazy(() =>
  import("@/components/tabs/SalesExecutiveTab").then(m => ({ default: m.SalesExecutiveTab })));
const OrganizationsTab = lazy(() =>
  import("@/components/tabs/OrganizationsTab").then(m => ({ default: m.OrganizationsTab })));
const ReportsTab = lazy(() =>
  import("@/components/tabs/ReportsTab").then(m => ({ default: m.ReportsTab })));
const CommunicationTab = lazy(() =>
  import("@/components/tabs/CommunicationTab").then(m => ({ default: m.CommunicationTab })));
const RegularizationAdminTab = lazy(() =>
  import("@/components/tabs/RegularizationAdminTab").then(m => ({ default: m.RegularizationAdminTab })));

// Lightweight loading fallback for Suspense
const TabLoader = () => (
  <div className="flex items-center justify-center h-48">
    <Loader2 className="w-6 h-6 animate-spin text-muted-foreground" />
  </div>
);


const Index = () => {
  const { user } = useAuth();
  const rawRole = user?.roleCode || "";
  const isGlobalAdmin = !!user?.isGlobalAdmin;
  const activeOrgId = sessionStorage.getItem("organizationId");
  const isImpersonating = isGlobalAdmin && activeOrgId && activeOrgId !== "null";
  
  const userRole = (isGlobalAdmin && !isImpersonating) ? "superadmin" : rawRole.toLowerCase();
  const isAdmin = ["admin", "manager", "sr_mgr", "head"].includes(rawRole.toLowerCase());
  
  let storedDashboard = user?.defaultDashboard || "";
  if (storedDashboard && storedDashboard.startsWith("/")) {
      storedDashboard = storedDashboard.substring(1);
  }
  const initialTab = userRole === "superadmin" ? "organizations"
                   : userRole === "admin" ? "admin-dashboard" 
                   : (userRole === "manager" || userRole === "regional_manager" || rawRole?.toLowerCase() === "regional manager") ? "rm-dashboard"
                   : userRole === "vendor" ? "vendor-portal"
                   : "employee-dashboard";
                   
  const [activeTab, setActiveTab] = useState(initialTab);
  const [tabHistory, setTabHistory] = useState<string[]>([initialTab]);
  const [isDark, setIsDark] = useState(false);

  const handleTabChange = (newTab: string) => {
    if (newTab !== activeTab) {
      setTabHistory(prev => [...prev, newTab]);
      setActiveTab(newTab);
      window.scrollTo(0, 0);
    }
  };

  const handleBack = () => {
    if (tabHistory.length <= 1) return;
    const prevTab = tabHistory[tabHistory.length - 2];
    setTabHistory(prev => prev.slice(0, -1));
    setActiveTab(prevTab);
    window.scrollTo(0, 0);
  };

  useEffect(() => {
    document.documentElement.classList.toggle("dark", isDark);
  }, [isDark]);

  useEffect(() => {
    const handleEventTabChange = (e: any) => {
      if (e.detail) {
        handleTabChange(e.detail);
      }
    };
    window.addEventListener("changeTab", handleEventTabChange);
    return () => window.removeEventListener("changeTab", handleEventTabChange);
  }, [activeTab]);

  const handleThemeToggle = () => {
    setIsDark(!isDark);
  };

  const renderTabContent = () => {
    switch (activeTab) {
      case "organizations":
        return <OrganizationsTab />;
      case "organization-details":
        return <OrganizationDetailsTab />;
      case "superadmin-sites":
        return <SuperAdminSitesTab />;
      case "superadmin-modules":
        return <SuperAdminModulesTab />;
      case "master-setup":
        return <MasterSetupTab />;
      case "rm-dashboard":
        return <RMDashboard />;
      case "rm-team":
        return <RMTeamManagement />;
      case "rm-territory":
        return <RMTerritory />;
      case "rm-distributors":
        return <RMDistributors />;
      case "team-management":
        return <MasterSetupTab isTeamManagementView={true} defaultMaster="employees" />;
      case "sales-executive":
      case "territory-management":
      case "distributor-monitoring":
      case "sales-monitoring":
        const subTabMap: Record<string, string> = {
          "territory-management": "territory-setup",
          "distributor-monitoring": "distributor-linkage",
          "sales-monitoring": "targets-performance",
        };
        const initialSubTab = subTabMap[activeTab];
        return <SalesExecutiveTab defaultSubTab={initialSubTab} key={activeTab} />;
      // FIX: Matches the ID in TopNavigation
      case "admin-dashboard":
        return <AdminDashboard />;
      case "employees": 
        return <EmployeePortalTab />;
      case "employee-portal":
        return <EmployeePortalTab />;
      case "employee-dashboard":
        return <EmployeeDashboard />;
      case "product-booking":
        return <EmployeeProductBooking />;
      case "admin-orders":
        return <AdminOrdersTab />;
      case "inventory-management":
        return <InventoryManagementTab />;
      case "vendor-portal":
        return <VendorPortalTab />;
      case "my-daily-tracking":
        return <DailyTrackingTab viewMode="self" />;
      case "team-daily-tracking":
        return <DailyTrackingTab viewMode="team" />;
      case "daily-tracking":
        return <DailyTrackingTab viewMode={isAdmin ? "team" : "self"} />;
      case "meetings":
        return <MeetingsTab />;
      case "team-tracking":
        return (
          <div className="space-y-6">
            <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
              <div>
                <h2 className="text-2xl font-bold">Team Tracking Management</h2>
                <p className="text-muted-foreground">Monitor team field operations, analytics, distances, and reimbursements.</p>
              </div>
            </div>
            <AdminLiveTracking />
          </div>
        );
      case "live-tracking":
      case "my-live-tracking":
        return (
          <div className="space-y-6">
            <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
              <div>
                <h2 className="text-2xl font-bold">Live Tracking</h2>
                <p className="text-muted-foreground">Monitor your field operations, distances, and reimbursements.</p>
              </div>
            </div>
            <LiveTrackingMap />
          </div>
        );
      case "reports":
        return <ReportsTab />;
      case "alerts":
        return <AlertsTab />;
      case "documents":
        return <DocumentsTab />;
      case "communication":
        return <CommunicationTab />;
      case "projects":
        return <ProjectsTab />;
      case "permissions":
        return <PermissionsTab />;
      case "approvals":
        return <ApprovalsTab />;
      case "profile":
        return <ProfileTab />;
      default:
        return <MasterSetupTab />;
    }
  };

  return (
    <MasterDataProvider>
      <div className="h-[100dvh] w-full flex flex-col overflow-hidden relative">
        <TopNavigation
          activeTab={activeTab}
          onTabChange={handleTabChange}
          isDark={isDark}
          onThemeToggle={handleThemeToggle}
          onBack={handleBack}
          canGoBack={tabHistory.length > 1}
        />

        <main className="flex-1 overflow-y-auto pt-20 px-2 md:px-4 md:pt-24 pb-6 w-full overflow-x-hidden flex flex-col">
          <div className="max-w-7xl mx-auto h-full w-full flex-1 flex flex-col">
            {(activeTab === "master-setup" || activeTab === "admin-dashboard") && <KPICards />}

            <AnimatePresence mode="wait">
              <motion.div
                key={activeTab}
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -20 }}
                transition={{ duration: 0.3 }}
              >
                {/* PERFORMANCE: Suspense catches lazy-loaded tabs while their chunk downloads */}
                <Suspense fallback={<TabLoader />}>
                  {renderTabContent()}
                </Suspense>
              </motion.div>
            </AnimatePresence>
          </div>
        </main>
        <BottomNavigation activeTab={activeTab} onTabChange={handleTabChange} />
      </div>
    </MasterDataProvider>
  );
};

export default Index;