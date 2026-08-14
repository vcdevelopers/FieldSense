import React, { useState, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Checkbox } from "@/components/ui/checkbox";
import { GlassModal } from "@/components/ui/GlassModal";
import { CheckCircle2, Save } from "lucide-react";
import { toast } from "sonner";

export interface Permission {
  module: string;
  view: boolean;
  create: boolean;
  edit: boolean;
  delete: boolean;
  approve: boolean;
  export: boolean;
}

interface PermissionMatrixModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  initialPermissions?: Permission[];
  onSave: (permissions: Permission[]) => void;
}

// Ensure these match standard frontend labels
const DEFAULT_MODULES = [
  "dashboard",
  "vendor_profile",
  "vendor_products",
  "purchase_orders",
  "deliveries",
  "invoices",
  "notifications"
];

export function PermissionMatrixModal({ isOpen, onClose, title, initialPermissions, onSave }: PermissionMatrixModalProps) {
  const [permissions, setPermissions] = useState<Permission[]>([]);

  useEffect(() => {
    if (initialPermissions && initialPermissions.length > 0) {
      setPermissions([...initialPermissions]);
    } else {
      setPermissions(DEFAULT_MODULES.map(m => ({
        module: m, view: false, create: false, edit: false, delete: false, approve: false, export: false
      })));
    }
  }, [initialPermissions, isOpen]);

  const togglePermission = (moduleName: string, action: keyof Permission) => {
    setPermissions(prev => prev.map(p => {
      if (p.module === moduleName) {
        return { ...p, [action]: !p[action] };
      }
      return p;
    }));
  };

  const handleSave = () => {
    onSave(permissions);
    toast.success("Permissions updated successfully!");
    onClose();
  };

  return (
    <GlassModal isOpen={isOpen} onClose={onClose} title={title}>
      <div className="space-y-4 pt-4 max-h-[60vh] overflow-y-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Module</TableHead>
              <TableHead className="text-center">View</TableHead>
              <TableHead className="text-center">Create</TableHead>
              <TableHead className="text-center">Edit</TableHead>
              <TableHead className="text-center">Delete</TableHead>
              <TableHead className="text-center">Approve</TableHead>
              <TableHead className="text-center">Export</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {permissions.map((p) => (
              <TableRow key={p.module}>
                <TableCell className="font-medium capitalize">{p.module.replace('_', ' ')}</TableCell>
                <TableCell className="text-center">
                  <Checkbox checked={p.view} onCheckedChange={() => togglePermission(p.module, 'view')} />
                </TableCell>
                <TableCell className="text-center">
                  <Checkbox checked={p.create} onCheckedChange={() => togglePermission(p.module, 'create')} />
                </TableCell>
                <TableCell className="text-center">
                  <Checkbox checked={p.edit} onCheckedChange={() => togglePermission(p.module, 'edit')} />
                </TableCell>
                <TableCell className="text-center">
                  <Checkbox checked={p.delete} onCheckedChange={() => togglePermission(p.module, 'delete')} />
                </TableCell>
                <TableCell className="text-center">
                  <Checkbox checked={p.approve} onCheckedChange={() => togglePermission(p.module, 'approve')} />
                </TableCell>
                <TableCell className="text-center">
                  <Checkbox checked={p.export} onCheckedChange={() => togglePermission(p.module, 'export')} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <div className="flex justify-end gap-2 mt-4 pt-4 border-t">
        <Button variant="outline" onClick={onClose}>Cancel</Button>
        <Button onClick={handleSave} className="bg-primary hover:bg-primary/90">
          <Save className="w-4 h-4 mr-2" />
          Save Permissions
        </Button>
      </div>
    </GlassModal>
  );
}
