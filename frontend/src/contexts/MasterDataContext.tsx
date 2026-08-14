import React, { createContext, useContext, useState, ReactNode, useMemo, useCallback } from "react";
import {
  Employee,
  Role,
  Department,
  StatusMaster,
  Project,
  getRoleName,
  getDepartmentName,
  getStatusName,
  getEligibleOpsManagerEmployees,
  getAssignableEmployees,
} from "@/data/masterData";
import {
  Distributor,
  Territory,
  SalesExecutive,
  SalesTarget,
  DistributorLink,
  Meeting,
  Product,
  Category,
  UOM,
  Location,
  Vendor,
  TrackingEntry,
  Alert,
  RolePermission,
  ReportingManager,
  Lead,
  Customer,
  AttendanceEntry,
  GeoFenceAlert,
  LeaveBalance,
  PerformanceMetric,
  POSTerminal,
  POSAlert,
  EmployeeTask,
  Site,
  RegularizationRequest,
} from "@/data/sharedTypes";

// Re-export types for convenience
export type { Employee, Role, Department, StatusMaster, Project };
export type {
  Distributor,
  Territory,
  SalesExecutive,
  SalesTarget,
  DistributorLink,
  Meeting,
  Product,
  Category,
  UOM,
  Location,
  Vendor,
  TrackingEntry,
  Alert,
  RolePermission,
  ReportingManager,
  Lead,
  Customer,
  AttendanceEntry,
  GeoFenceAlert,
  LeaveBalance,
  PerformanceMetric,
  POSTerminal,
  POSAlert,
  Site,
  RegularizationRequest,
} from "@/data/sharedTypes";

// ============= INITIAL DATA =============
// PERF: Static initial data arrays removed — API data overwrites them immediately anyway.
// This reduces JS bundle size by ~15KB and startup memory usage.

// ============= CONTEXT TYPE =============


interface MasterDataContextType {
  // Core Data
  sites: Site[];
  setSites: React.Dispatch<React.SetStateAction<Site[]>>;
  employees: Employee[];
  roles: Role[];
  departments: Department[];
  statusMaster: StatusMaster[];
  projects: Project[];

  // Extended Data
  distributors: Distributor[];
  territories: Territory[];
  salesExecutives: SalesExecutive[];
  salesTargets: SalesTarget[];
  distributorLinks: DistributorLink[];
  meetings: Meeting[];
  products: Product[];
  categories: Category[];
  uoms: UOM[];
  locations: Location[];
  vendors: Vendor[];
  alerts: Alert[];
  rolePermissions: RolePermission[];
  reportingManagers: ReportingManager[];
  leads: Lead[];
  customers: Customer[];
  attendanceEntries: AttendanceEntry[];
  geoFenceAlerts: GeoFenceAlert[];
  leaveBalances: LeaveBalance[];
  performanceMetrics: PerformanceMetric[];
  posTerminals: POSTerminal[];
  posAlerts: POSAlert[];
  trackingEntries: TrackingEntry[];
  employeeTasks: EmployeeTask[];
  regularizationRequests: RegularizationRequest[];

  // Core Setters
  setEmployees: React.Dispatch<React.SetStateAction<Employee[]>>;
  setRoles: React.Dispatch<React.SetStateAction<Role[]>>;
  setDepartments: React.Dispatch<React.SetStateAction<Department[]>>;
  setStatusMaster: React.Dispatch<React.SetStateAction<StatusMaster[]>>;
  setProjects: React.Dispatch<React.SetStateAction<Project[]>>;

  // Extended Setters
  setDistributors: React.Dispatch<React.SetStateAction<Distributor[]>>;
  setTerritories: React.Dispatch<React.SetStateAction<Territory[]>>;
  setSalesExecutives: React.Dispatch<React.SetStateAction<SalesExecutive[]>>;
  setSalesTargets: React.Dispatch<React.SetStateAction<SalesTarget[]>>;
  setDistributorLinks: React.Dispatch<React.SetStateAction<DistributorLink[]>>;
  setMeetings: React.Dispatch<React.SetStateAction<Meeting[]>>;
  setProducts: React.Dispatch<React.SetStateAction<Product[]>>;
  setCategories: React.Dispatch<React.SetStateAction<Category[]>>;
  setUoms: React.Dispatch<React.SetStateAction<UOM[]>>;
  setLocations: React.Dispatch<React.SetStateAction<Location[]>>;
  setVendors: React.Dispatch<React.SetStateAction<Vendor[]>>;
  setAlerts: React.Dispatch<React.SetStateAction<Alert[]>>;
  setRolePermissions: React.Dispatch<React.SetStateAction<RolePermission[]>>;
  setReportingManagers: React.Dispatch<React.SetStateAction<ReportingManager[]>>;
  setLeads: React.Dispatch<React.SetStateAction<Lead[]>>;
  setCustomers: React.Dispatch<React.SetStateAction<Customer[]>>;
  setAttendanceEntries: React.Dispatch<React.SetStateAction<AttendanceEntry[]>>;
  setGeoFenceAlerts: React.Dispatch<React.SetStateAction<GeoFenceAlert[]>>;
  setLeaveBalances: React.Dispatch<React.SetStateAction<LeaveBalance[]>>;
  setPerformanceMetrics: React.Dispatch<React.SetStateAction<PerformanceMetric[]>>;
  setPosTerminals: React.Dispatch<React.SetStateAction<POSTerminal[]>>;
  setPosAlerts: React.Dispatch<React.SetStateAction<POSAlert[]>>;
  setTrackingEntries: React.Dispatch<React.SetStateAction<TrackingEntry[]>>;
  setEmployeeTasks: React.Dispatch<React.SetStateAction<EmployeeTask[]>>;
  setRegularizationRequests: React.Dispatch<React.SetStateAction<RegularizationRequest[]>>;

  // Helper functions - Core
  getRoleNameById: (roleId: string) => string;
  getDepartmentNameById: (departmentId: string) => string;
  getStatusNameById: (statusId: string) => string;
  getEmployeeById: (id: string) => Employee | undefined;
  getEmployeeNameById: (id: string) => string;

  // Helper functions - Extended
  getDistributorById: (id: string) => Distributor | undefined;
  getDistributorNameById: (id: string) => string;
  getTerritoryById: (id: string) => Territory | undefined;
  getTerritoryNameById: (id: string) => string;
  getSalesExecutiveById: (id: string) => SalesExecutive | undefined;
  getSalesExecutiveNameById: (id: string) => string;
  getProductById: (id: string) => Product | undefined;
  getProductNameById: (id: string) => string;
  getLocationById: (id: string) => Location | undefined;
  getLocationNameById: (id: string) => string;
  getVendorById: (id: string) => Vendor | undefined;
  getVendorNameById: (id: string) => string;
  getCategoryById: (id: string) => Category | undefined;
  getCategoryNameById: (id: string) => string;

  // Derived data
  eligibleOpsManagerEmployees: Employee[];
  assignableEmployees: Employee[];
  activeRoles: Role[];
  activeDepartments: Department[];
  activeStatuses: StatusMaster[];
  activeDistributors: Distributor[];
  activeTerritories: Territory[];
  activeSalesExecutives: SalesExecutive[];
  activeProducts: Product[];
  activeLocations: Location[];
  activeVendors: Vendor[];
  unresolvedAlerts: Alert[];
  salesEmployees: Employee[];

  isLoading: boolean;

  // On-demand data loaders for heavy modules (CRM, Inventory)
  loadCrmData: () => void;
  loadInventoryData: () => void;
}

const MasterDataContext = createContext<MasterDataContextType | undefined>(undefined);

export function MasterDataProvider({ children }: { children: ReactNode }) {
  // Core state
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [roles, setRoles] = useState<Role[]>([]);
  const [sites, setSites] = useState<Site[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [statusMaster, setStatusMaster] = useState<StatusMaster[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);

  // Fetch from backend on mount
  React.useEffect(() => {
    // Dynamically detect hostname so mobile devices accessing via local IP can connect
    const host = window.location.hostname;
    const BASE = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api` : `/api`;
    const getHeaders = () => ({
      "Content-Type": "application/json",
      "X-User-Id": sessionStorage.getItem("userId") || "",
      "X-User-Role": sessionStorage.getItem("userRole") || "",
      "X-Organization-Id": sessionStorage.getItem("organizationId") || "",
    });
    const get = (url: string) => fetch(url, { headers: getHeaders() }).then(res => res.json()).catch(() => null);

    // PERFORMANCE: Phase 1 — Core entities only (needed for app shell, navigation, permissions)
    // These are fetched immediately on mount. ~8 requests instead of 20+.
    Promise.all([
      get(`${BASE}/auth/me/`),
      get(`${BASE}/employees/`),
      get(`${BASE}/roles/`),
      get(`${BASE}/departments/`),
      get(`${BASE}/status-masters/`),
      get(`${BASE}/role-permissions/`),
      get(`${BASE}/reporting-managers/`),
      get(`${BASE}/sites/`),
    ]).then(([meData, empData, roleData, deptData, statusData, permData, repData, siteData]) => {
      if (meData && !meData.error) {
        sessionStorage.setItem("userRole", meData.roleCode);
        sessionStorage.setItem("isGlobalAdmin", meData.isGlobalAdmin ? "true" : "false");
        sessionStorage.setItem("modulesEnabled", JSON.stringify(meData.modulesEnabled || []));
        sessionStorage.setItem("permissions", JSON.stringify(meData.permissions || {}));
        sessionStorage.setItem("trackingEnabled", meData.trackingEnabled ? "true" : "false");
        sessionStorage.setItem("defaultDashboard", meData.defaultDashboard || "");
      }
      if (Array.isArray(empData)) setEmployees(empData);
      if (Array.isArray(roleData)) setRoles(roleData);
      if (Array.isArray(deptData)) setDepartments(deptData);
      if (Array.isArray(statusData)) setStatusMaster(statusData);
      if (Array.isArray(permData)) setRolePermissions(permData);
      if (Array.isArray(repData)) setReportingManagers(repData);
      if (Array.isArray(siteData)) setSites(siteData);
    });

    // PERFORMANCE: Phase 2 — Core Ops entities needed for the app shell and immediate tracking status.
    // We moved tracking-entries and attendance back to Phase 2 so the "Check In" button doesn't flicker.
    // They are lightweight now due to the 30-day filters on the backend.
    Promise.all([
      get(`${BASE}/ops/alerts/`),
      get(`${BASE}/ops/tracking-entries/`),
      get(`${BASE}/ops/attendance/`),
    ]).then(([alertData, teData, attData]) => {
      if (Array.isArray(alertData)) setAlerts(alertData);
      if (Array.isArray(teData)) setTrackingEntries(teData);
      if (Array.isArray(attData)) setAttendanceEntries(attData);
    }).finally(() => {
      setIsLoading(false);
    });

    // PERFORMANCE: Phase 3 — Secondary ops entities loaded in background (non-blocking).
    // These are deferred ~500ms so they don't compete with Phase 1+2 for bandwidth.
    setTimeout(() => {
      Promise.all([
        get(`${BASE}/ops/geofence-alerts/`),
        get(`${BASE}/ops/leave-balances/`),
        get(`${BASE}/ops/performance-metrics/`),
        get(`${BASE}/ops/regularization-requests/`),
        get(`${BASE}/ops/meetings/`),
        get(`${BASE}/ops/employee-tasks/`),
      ]).then(([geoData, lbData, pmData, regData, meetData, etData]) => {
        if (Array.isArray(geoData)) setGeoFenceAlerts(geoData);
        if (Array.isArray(lbData)) setLeaveBalances(lbData);
        if (Array.isArray(pmData)) setPerformanceMetrics(pmData);
        if (Array.isArray(regData)) setRegularizationRequests(regData);
        if (Array.isArray(meetData)) setMeetings(meetData);
        if (Array.isArray(etData)) setEmployeeTasks(etData);
      });
    }, 500);

    // PERFORMANCE: CRM and Inventory data are NOT loaded on mount.
    // They are loaded on-demand via loadCrmData() / loadInventoryData() callbacks
    // exposed in the context, called by the respective tab components on first mount.

    // PERFORMANCE: Auto-refresh conditional on page visibility and user role.
    // Vendors and office-only staff don't need live tracking polls.
    const REFRESH_INTERVAL = 60 * 1000; // 60 seconds
    const userRole = sessionStorage.getItem("userRole") || "";
    const needsLiveTracking = !['VENDOR', 'vendor'].includes(userRole);

    let intervalId: ReturnType<typeof setInterval> | null = null;
    if (needsLiveTracking) {
      intervalId = setInterval(() => {
        // PERF: Only poll when the tab is visible to avoid background CPU/network waste
        if (document.visibilityState !== 'visible') return;
        Promise.all([
          get(`${BASE}/ops/attendance/`),
          get(`${BASE}/ops/tracking-entries/`),
          get(`${BASE}/ops/regularization-requests/`),
        ]).then(([attData, teData, regData]) => {
          if (Array.isArray(attData)) setAttendanceEntries(attData);
          if (Array.isArray(teData)) setTrackingEntries(teData);
          if (Array.isArray(regData)) setRegularizationRequests(regData);
        });
      }, REFRESH_INTERVAL);
    }

    return () => { if (intervalId) clearInterval(intervalId); };
  }, []);

  // On-demand loader for CRM data — called by SalesExecutiveTab / DistributorMaster on first mount
  const loadCrmData = React.useCallback(() => {
    const BASE = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api` : `/api`;
    const getHeaders = () => ({
      "Content-Type": "application/json",
      "X-User-Id": sessionStorage.getItem("userId") || "",
      "X-User-Role": sessionStorage.getItem("userRole") || "",
      "X-Organization-Id": sessionStorage.getItem("organizationId") || "",
    });
    const get = (url: string) => fetch(url, { headers: getHeaders() }).then(res => res.json()).catch(() => null);
    Promise.all([
      get(`${BASE}/crm/distributors/`),
      get(`${BASE}/crm/territories/`),
      get(`${BASE}/crm/sales-executives/`),
      get(`${BASE}/crm/sales-targets/`),
      get(`${BASE}/crm/distributor-links/`),
      get(`${BASE}/crm/leads/`),
      get(`${BASE}/crm/customers/`),
    ]).then(([distData, terrData, seData, stData, dlData, leadData, custData]) => {
      if (Array.isArray(distData)) setDistributors(distData);
      if (Array.isArray(terrData)) setTerritories(terrData);
      if (Array.isArray(seData)) setSalesExecutives(seData);
      if (Array.isArray(stData)) setSalesTargets(stData);
      if (Array.isArray(dlData)) setDistributorLinks(dlData);
      if (Array.isArray(leadData)) setLeads(leadData);
      if (Array.isArray(custData)) setCustomers(custData);
    });
  }, []);

  // On-demand loader for Inventory data — called by InventoryManagementTab on first mount
  const loadInventoryData = React.useCallback(() => {
    const BASE = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api` : `/api`;
    const getHeaders = () => ({
      "Content-Type": "application/json",
      "X-User-Id": sessionStorage.getItem("userId") || "",
      "X-User-Role": sessionStorage.getItem("userRole") || "",
      "X-Organization-Id": sessionStorage.getItem("organizationId") || "",
    });
    const get = (url: string) => fetch(url, { headers: getHeaders() }).then(res => res.json()).catch(() => null);
    Promise.all([
      get(`${BASE}/inventory/products/`),
      get(`${BASE}/inventory/categories/`),
      get(`${BASE}/inventory/uoms/`),
      get(`${BASE}/inventory/locations/`),
      get(`${BASE}/inventory/vendors/`),
      get(`${BASE}/inventory/pos-terminals/`),
      get(`${BASE}/inventory/pos-alerts/`),
    ]).then(([prodData, catData, uomData, locData, vendData, termData, paData]) => {
      if (Array.isArray(prodData)) setProducts(prodData);
      if (Array.isArray(catData)) setCategories(catData);
      if (Array.isArray(uomData)) setUoms(uomData);
      if (Array.isArray(locData)) setLocations(locData);
      if (Array.isArray(vendData)) setVendors(vendData);
      if (Array.isArray(termData)) setPosTerminals(termData);
      if (Array.isArray(paData)) setPosAlerts(paData);
    });
  }, []);

  // Extended state
  const [distributors, setDistributors] = useState<Distributor[]>([]);
  const [territories, setTerritories] = useState<Territory[]>([]);
  const [salesExecutives, setSalesExecutives] = useState<SalesExecutive[]>([]);
  const [salesTargets, setSalesTargets] = useState<SalesTarget[]>([]);
  const [distributorLinks, setDistributorLinks] = useState<DistributorLink[]>([]);
  const [meetings, setMeetings] = useState<Meeting[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [uoms, setUoms] = useState<UOM[]>([]);
  const [locations, setLocations] = useState<Location[]>([]);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [rolePermissions, setRolePermissions] = useState<RolePermission[]>([]);
  const [reportingManagers, setReportingManagers] = useState<ReportingManager[]>([]);

  const [leads, setLeads] = useState<Lead[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [attendanceEntries, setAttendanceEntries] = useState<AttendanceEntry[]>([]);
  const [geoFenceAlerts, setGeoFenceAlerts] = useState<GeoFenceAlert[]>([]);
  const [leaveBalances, setLeaveBalances] = useState<LeaveBalance[]>([]);
  const [performanceMetrics, setPerformanceMetrics] = useState<PerformanceMetric[]>([]);
  const [posTerminals, setPosTerminals] = useState<POSTerminal[]>([]);
  const [posAlerts, setPosAlerts] = useState<POSAlert[]>([]);
  const [trackingEntries, setTrackingEntries] = useState<TrackingEntry[]>([]);
  const [employeeTasks, setEmployeeTasks] = useState<EmployeeTask[]>([]);
  const [regularizationRequests, setRegularizationRequests] = useState<RegularizationRequest[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  // Core helper functions
  const getRoleNameById = useCallback((roleId: string) => getRoleName(roleId, roles), [roles]);
  const getDepartmentNameById = useCallback((departmentId: string) => getDepartmentName(departmentId, departments), [departments]);
  const getStatusNameById = useCallback((statusId: string) => getStatusName(statusId, statusMaster), [statusMaster]);
  const getEmployeeById = useCallback((id: string) => employees.find(e => e.id === id), [employees]);
  const getEmployeeNameById = useCallback((id: string) => {
    if (id === 'admin' || id === 'SYSTEM') return 'Superadmin';
    return employees.find(e => e.id === id)?.fullName || "Unknown";
  }, [employees]);

  // Extended helper functions
  const getDistributorById = useCallback((id: string) => distributors.find(d => d.id === id), [distributors]);
  const getDistributorNameById = useCallback((id: string) => distributors.find(d => d.id === id)?.firmName || "Unknown", [distributors]);
  const getTerritoryById = useCallback((id: string) => territories.find(t => t.id === id), [territories]);
  const getTerritoryNameById = useCallback((id: string) => territories.find(t => t.id === id)?.name || "Unknown", [territories]);
  const getSalesExecutiveById = useCallback((id: string) => salesExecutives.find(se => se.id === id || se.employeeId === id), [salesExecutives]);
  const getSalesExecutiveNameById = useCallback((id: string) => {
    const se = salesExecutives.find(s => s.id === id || s.employeeId === id);
    if (se) return se.fullName;
    const emp = employees.find(e => e.id === id);
    return emp?.fullName || "Unknown";
  }, [salesExecutives, employees]);
  const getProductById = useCallback((id: string) => products.find(p => p.id === id), [products]);
  const getProductNameById = useCallback((id: string) => products.find(p => p.id === id)?.name || "Unknown", [products]);
  const getLocationById = useCallback((id: string) => locations.find(l => l.id === id), [locations]);
  const getLocationNameById = useCallback((id: string) => locations.find(l => l.id === id)?.name || "Unknown", [locations]);
  const getVendorById = useCallback((id: string) => vendors.find(v => v.id === id), [vendors]);
  const getVendorNameById = useCallback((id: string) => vendors.find(v => v.id === id)?.name || "Unknown", [vendors]);
  const getCategoryById = useCallback((id: string) => categories.find(c => c.id === id), [categories]);
  const getCategoryNameById = useCallback((id: string) => categories.find(c => c.id === id)?.name || "Unknown", [categories]);

  // Derived data - Core
  const eligibleOpsManagerEmployees = useMemo(
    () => getEligibleOpsManagerEmployees(employees, roles, departments, statusMaster),
    [employees, roles, departments, statusMaster]
  );

  const assignableEmployees = useMemo(
    () => getAssignableEmployees(employees, roles, departments, statusMaster),
    [employees, roles, departments, statusMaster]
  );

  const activeRoles = useMemo(() => roles.filter(r => r.activeStatus), [roles]);
  const activeDepartments = useMemo(() => departments.filter(d => d.activeStatus), [departments]);
  const activeStatuses = useMemo(() => statusMaster.filter(s => s.activeStatus), [statusMaster]);

  // Derived data - Extended
  const activeDistributors = useMemo(() => distributors.filter(d => d.activeStatus), [distributors]);
  const activeTerritories = useMemo(() => territories.filter(t => t.status === "Active"), [territories]);
  const activeSalesExecutives = useMemo(() => salesExecutives.filter(se => se.status === "Active"), [salesExecutives]);
  const activeProducts = useMemo(() => products.filter(p => p.status === "Active"), [products]);
  const activeLocations = useMemo(() => locations.filter(l => l.status === "Active"), [locations]);
  const activeVendors = useMemo(() => vendors.filter(v => v.status === "Active"), [vendors]);
  const unresolvedAlerts = useMemo(() => alerts.filter(a => !a.resolved), [alerts]);

  // Sales employees (employees in Sales department)
  const salesEmployees = useMemo(() => {
    const salesDeptId = departments.find(d => d.departmentName === "Sales")?.id;
    return employees.filter(e => e.departmentId === salesDeptId && e.accountStatus);
  }, [employees, departments]);

  const value: MasterDataContextType = {
    // Core Data
    sites,
    employees,
    roles,
    departments,
    statusMaster,
    projects,

    // Extended Data
    distributors,
    territories,
    salesExecutives,
    salesTargets,
    distributorLinks,
    meetings,
    products,
    categories,
    uoms,
    locations,
    vendors,
    alerts,
    rolePermissions,
    reportingManagers,
    leads,
    customers,
    attendanceEntries,
    geoFenceAlerts,
    leaveBalances,
    performanceMetrics,
    posTerminals,
    posAlerts,
    trackingEntries,
    employeeTasks,
    regularizationRequests,

    // Core Setters
    setSites,
    setEmployees,
    setRoles,
    setDepartments,
    setStatusMaster,
    setProjects,

    // Extended Setters
    setDistributors,
    setTerritories,
    setSalesExecutives,
    setSalesTargets,
    setDistributorLinks,
    setMeetings,
    setProducts,
    setCategories,
    setUoms,
    setLocations,
    setVendors,
    setAlerts,
    setRolePermissions,
    setReportingManagers,
    setLeads,
    setCustomers,
    setAttendanceEntries,
    setGeoFenceAlerts,
    setLeaveBalances,
    setPerformanceMetrics,
    setPosTerminals,
    setPosAlerts,
    setTrackingEntries,
    setEmployeeTasks,
    setRegularizationRequests,

    // Helper functions - Core
    getRoleNameById,
    getDepartmentNameById,
    getStatusNameById,
    getEmployeeById,
    getEmployeeNameById,

    // Helper functions - Extended
    getDistributorById,
    getDistributorNameById,
    getTerritoryById,
    getTerritoryNameById,
    getSalesExecutiveById,
    getSalesExecutiveNameById,
    getProductById,
    getProductNameById,
    getLocationById,
    getLocationNameById,
    getVendorById,
    getVendorNameById,
    getCategoryById,
    getCategoryNameById,

    // Derived data
    eligibleOpsManagerEmployees,
    assignableEmployees,
    activeRoles,
    activeDepartments,
    activeStatuses,
    activeDistributors,
    activeTerritories,
    activeSalesExecutives,
    activeProducts,
    activeLocations,
    activeVendors,
    unresolvedAlerts,
    salesEmployees,
    isLoading,
    // On-demand loaders — call these from tab components to load CRM/Inventory data
    loadCrmData,
    loadInventoryData,
  };

  return (
    <MasterDataContext.Provider value={value}>
      {children}
    </MasterDataContext.Provider>
  );
}

export function useMasterData() {
  const context = useContext(MasterDataContext);
  if (context === undefined) {
    throw new Error("useMasterData must be used within a MasterDataProvider");
  }
  return context;
}
