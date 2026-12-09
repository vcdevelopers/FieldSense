"""Apply manually reviewed ownership evidence without interpreting legacy identifiers."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Employee, Organization


EMPLOYEE_MODELS = (
    "AttendanceEntry", "TrackingEntry", "RegularizationRequest", "TravelExpense",
    "GeoFenceAlert", "EmployeeTask", "LeaveBalance", "PerformanceMetric",
    "EmployeeWallet", "WithdrawalRequest", "LeaveRequest",
)
OWNER_FIELDS = {name: ("employee",) for name in EMPLOYEE_MODELS}
OWNER_FIELDS.update(
    Meeting=("organizer_employee",),
    Message=("sender_employee", "recipient_employee"),
    Alert=("subject_employee",),
    VehicleConfig=(),
)
OPTIONAL_FIELDS = {"subject_employee", "recipient_employee"}


class Command(BaseCommand):
    app_label = "ops"
    owner_fields = OWNER_FIELDS

    help = "Classify Ops ownership and optionally apply an independently reviewed evidence manifest."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true")
        mode.add_argument("--apply", action="store_true")
        parser.add_argument("--evidence", type=Path)
        parser.add_argument("--batch-size", type=int, default=500)

    def load_evidence(self, path):
        evidence = defaultdict(list)
        if not path:
            return evidence
        try:
            payload = path.read_bytes()
            entries = json.loads(payload)
        except (OSError, ValueError) as exc:
            raise CommandError("Unable to read the ownership evidence manifest.") from exc
        if not isinstance(entries, list):
            raise CommandError("Expected a JSON array of reviewed evidence entries.")
        for entry in entries:
            if not isinstance(entry, dict):
                raise CommandError("Expected an evidence object.")
            name = entry.get("model")
            if not isinstance(name, str) or name not in self.owner_fields:
                raise CommandError("Invalid model in evidence manifest.")
            allowed = {"model", "pk", "source", "organization"} | set(self.owner_fields[name])
            if set(entry) - allowed or any(
                not self.valid_evidence_value(field, entry.get(field))
                for field in entry.keys() | {"pk", "source", "organization"}
            ):
                raise CommandError("Evidence requires a record ID, organization ID and audit source reference.")
            evidence[(name, entry["pk"])].append(entry)
        self.stdout.write(f"Evidence SHA256 {hashlib.sha256(payload).hexdigest()}")
        return evidence

    def valid_evidence_value(self, field, value):
        return isinstance(value, str) and bool(value.strip()) and len(value) <= 200

    def selected_columns(self, name, fields):
        columns = ("pk", "organization", *fields)
        if name == "Message":
            columns += ("receiverId", "groupName")
        elif name == "Alert":
            columns += ("relatedEntityType",)
        return columns

    def classify(self, row, fields, entries, apply):
        ownership = ("organization", *fields)
        current = {field: getattr(row, f"{field}_id") for field in ownership}
        required = set(ownership) - OPTIONAL_FIELDS
        if "recipient_employee" in fields and (row.receiverId or not row.groupName):
            required.add("recipient_employee")
        if "subject_employee" in fields and row.relatedEntityType in ("employee", "meeting"):
            required.add("subject_employee")
        complete = all(current[field] for field in required)
        if len(entries) > 1:
            return "conflict"
        if not entries:
            if complete:
                return "verified"
            return "orphaned"
        evidence = entries[0]
        proposed = {field: evidence.get(field) for field in ownership}
        if any(current[field] and current[field] != proposed[field] for field in ownership):
            return "conflict"
        if complete and current == proposed:
            return "verified"
        if not all(proposed[field] for field in required):
            return "ambiguous"

        organizations = Organization.objects.all()
        employees = Employee.objects.all()
        if apply:
            organizations = organizations.select_for_update()
            employees = employees.select_for_update()
        org = organizations.filter(pk=proposed["organization"]).first()
        if org is None:
            return "orphaned"
        employee_ids = {proposed[field] for field in fields if proposed[field]}
        matching = set(employees.filter(
            pk__in=employee_ids, organization=org,
        ).values_list("pk", flat=True))
        if employee_ids != matching:
            # Transfers and inconsistent evidence require manual review.
            return "conflict" if Employee.objects.filter(pk__in=employee_ids - matching).exists() else "orphaned"
        if apply:
            changed = row.__class__.objects.filter(pk=row.pk, **{
                f"{field}_id": current[field] for field in ownership
            }).update(**{f"{field}_id": pk for field, pk in proposed.items()})
            return "assigned" if changed else "conflict"
        return "eligible"

    def handle(self, *args, **options):
        apply = options["apply"]
        if apply and options["evidence"] is None:
            raise CommandError("Apply mode requires independently reviewed --evidence.")
        batch_size = options["batch_size"]
        if batch_size < 1:
            raise CommandError("Batch size must be positive.")
        evidence = self.load_evidence(options["evidence"])
        for name, fields in self.owner_fields.items():
            model = apps.get_model(self.app_label, name)
            counts = Counter()
            columns = self.selected_columns(name, fields)
            last_pk = None
            while True:
                rows = model.objects.only(*columns).order_by("pk")
                if last_pk is not None:
                    rows = rows.filter(pk__gt=last_pk)
                if apply:
                    rows = rows.select_for_update()
                with transaction.atomic():
                    batch = list(rows[:batch_size])
                    if not batch:
                        break
                    for row in batch:
                        entries = evidence.pop((name, row.pk), [])
                        result = self.classify(row, fields, entries, apply)
                        counts[result] += 1
                        if result == "assigned":
                            transaction.on_commit(
                                lambda name=name, pk=row.pk: self.stdout.write(f"Assigned {name} {pk}")
                            )
                    last_pk = batch[-1].pk
            self.stdout.write(
                name + " " + " ".join(
                    f"{key}={counts[key]}" for key in
                    ("verified", "eligible", "assigned", "ambiguous", "orphaned", "conflict")
                )
            )
        if evidence:
            self.stdout.write(f"Evidence references to missing records {len(evidence)}")
        if not options["evidence"]:
            self.stdout.write("Automatic backfill unavailable. Legacy identifiers provide no verified provenance.")
