export type PermissionAction = 'view' | 'create' | 'edit' | 'delete' | 'approve' | 'export';

export const usePermissions = () => {
  const hasPermission = (module: string, action: PermissionAction = 'view'): boolean => {
    const isGlobalAdmin = sessionStorage.getItem("isGlobalAdmin") === "true";
    const roleCode = sessionStorage.getItem("userRole") || "";
    
    // Global admin has all permissions
    if (isGlobalAdmin) return true;
    
    // Parse permissions object
    let permissions: any = {};
    try {
      permissions = JSON.parse(sessionStorage.getItem("permissions") || "{}");
    } catch (e) {}
    
    if (permissions && permissions[module]) {
      return permissions[module][action] === true;
    }
    
    // Fallback logic based on modulesEnabled
    let modulesEnabled: string[] = [];
    try {
      modulesEnabled = JSON.parse(sessionStorage.getItem("modulesEnabled") || "[]");
    } catch (e) {}
    
    if (modulesEnabled.includes('All')) return true;
    if (modulesEnabled.includes(module)) {
      if (action === 'view') return true;
      
      // Let vendors edit their profile as fallback
      if (roleCode === 'VENDOR' && module === 'vendor_profile' && action === 'edit') return true;
      if (roleCode === 'VENDOR' && module === 'vendor_products' && (action === 'edit' || action === 'create')) return true;
    }
    
    return false;
  };

  return { hasPermission };
};
