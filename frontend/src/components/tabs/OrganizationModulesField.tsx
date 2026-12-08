interface OrganizationModulesFieldProps {
  options: readonly string[];
  enabled: string[];
  onChange: (modules: string[]) => void;
}

const moduleAliases: Record<string, string> = {
  "Sales Executive": "sales_executive",
  "Inventory Management": "inventory_management",
};

export function OrganizationModulesField({ options, enabled, onChange }: OrganizationModulesFieldProps) {
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium mb-2">Organization Modules</legend>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {options.map((name) => {
          const alias = moduleAliases[name];
          const checked = enabled.includes(name) || (!!alias && enabled.includes(alias));
          return (
            <label key={name} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="rounded border-input"
                checked={checked}
                onChange={event => onChange(event.currentTarget.checked
                  ? [...enabled, name]
                  : enabled.filter(module => module !== name && module !== alias))}
              />
              {name}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
