"""Apply reviewed CRM ownership evidence without interpreting legacy identifiers."""
from core.models import Employee, Organization
from ops.management.commands.backfill_ops_ownership import Command as OwnershipCommand

from crm.models import DistributorLink, SalesTarget, Territory


class Command(OwnershipCommand):
    app_label = "crm"
    owner_fields = {
        "Distributor": (),
        "Territory": ("sales_employee",),
        "Lead": (),
        "Customer": (),
        "SalesTarget": ("employee", "sales_territory"),
        "DistributorLink": ("sales_territory", "sales_employees"),
    }
    help = "Classify CRM ownership. Applying assignments requires an explicitly reviewed evidence file."

    def valid_evidence_value(self, field, value):
        validate = super().valid_evidence_value
        if field == "sales_employees":
            return (
                isinstance(value, list)
                and all(validate(field, item) for item in value)
                and len(set(value)) == len(value)
            )
        return validate(field, value)

    def selected_columns(self, name, fields):
        columns = super().selected_columns(name, tuple(field for field in fields if field != "sales_employees"))
        return (*columns, "distributorId") if name == "DistributorLink" else columns

    def classify(self, row, fields, entries, apply):
        if len(entries) > 1:
            return "conflict"
        if row.organization_id:
            if not entries:
                return "verified" if self.verified_relationships(row, apply) else "conflict"
            if any(
                (
                    set(row.sales_employees.values_list("pk", flat=True)) != set(value)
                    if field == "sales_employees" else getattr(row, f"{field}_id") != value
                )
                for field, value in entries[0].items() if field in ("organization", *fields)
            ):
                return "conflict"
            return "verified" if self.verified_relationships(row, apply) else "conflict"
        if not entries:
            return "orphaned"

        entry = entries[0]
        organization_id = entry["organization"]
        if not Organization.objects.filter(pk=organization_id, is_deleted=False).exists():
            return "orphaned"
        assigned = {"organization_id": organization_id}
        if isinstance(row, (SalesTarget, DistributorLink)) and not entry.get("sales_territory"):
            return "ambiguous"
        if isinstance(row, SalesTarget) and not entry.get("employee"):
            return "ambiguous"
        for field in fields:
            if field == "sales_employees":
                continue
            pk = entry.get(field)
            existing = getattr(row, f"{field}_id")
            if existing and existing != pk:
                return "conflict"
            if pk:
                model = row._meta.get_field(field).related_model
                relation = self.relation_state(model, pk, organization_id, apply)
                if relation != "verified":
                    return relation
            assigned[f"{field}_id"] = pk
        employee_ids = entry.get("sales_employees", [])
        if isinstance(row, DistributorLink):
            relation = self.relation_state(
                row._meta.get_field("distributorId").related_model, row.distributorId_id, organization_id, apply,
            )
            if relation != "verified":
                return relation
            if row.sales_employees.exclude(pk__in=employee_ids).exists():
                return "conflict"
            for employee_pk in employee_ids:
                relation = self.relation_state(Employee, employee_pk, organization_id, apply)
                if relation != "verified":
                    return relation
        if not apply:
            return "eligible"
        changed = type(row).objects.filter(pk=row.pk, organization__isnull=True).update(**assigned)
        if not changed:
            return "conflict"
        if employee_ids:
            row.sales_employees.add(*employee_ids)
        return "assigned"

    @staticmethod
    def relation_state(model, pk, organization_id, apply):
        records = model.objects.all()
        if apply:
            records = records.select_for_update()
        owners = list(records.filter(pk=pk).values_list("organization_id", flat=True))
        if not owners:
            return "orphaned"
        if not owners[0]:
            return "ambiguous"
        return "verified" if owners[0] == organization_id else "conflict"

    def verified_relationships(self, row, apply):
        # Historical employee assignments can outlive an employee's current organization.
        if isinstance(row, (SalesTarget, DistributorLink)):
            if self.relation_state(Territory, row.sales_territory_id, row.organization_id, apply) != "verified":
                return False
        if isinstance(row, SalesTarget):
            return bool(row.employee_id)
        if isinstance(row, DistributorLink):
            return row.distributorId.organization_id == row.organization_id
        return True
