"""Idempotent management command to migrate legacy plaintext passwords to Django hashes."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import Employee, RegistrationRequest
from core.services.password_service import (
    ensure_password_hashed,
    is_malformed_encoded_password,
    is_password_hashed,
    is_unusable_password,
)
from inventory.models import Vendor


class Command(BaseCommand):
    help = "Idempotently hash legacy plaintext passwords across Employee, Vendor, and RegistrationRequest."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Count records without modifying the database.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=200,
            help="Number of records per transaction batch (default: 200).",
        )
        parser.add_argument(
            "--verify",
            action="store_true",
            help="Verify all records after migration and report any remaining plaintext/malformed counts.",
        )

    def _process_model(self, model_cls, label: str, dry_run: bool, batch_size: int) -> dict:
        stats = {
            "total": 0,
            "already_hashed": 0,
            "migrated": 0,
            "malformed": 0,
            "empty": 0,
        }

        pks = list(model_cls.objects.order_by("pk").values_list("pk", flat=True))
        stats["total"] = len(pks)

        for start in range(0, len(pks), batch_size):
            batch_pks = pks[start : start + batch_size]
            with transaction.atomic():
                records = list(model_cls.objects.select_for_update().filter(pk__in=batch_pks))
                to_update = []
                for obj in records:
                    pwd = obj.password
                    if not pwd:
                        stats["empty"] += 1
                    elif is_unusable_password(pwd) or is_password_hashed(pwd):
                        stats["already_hashed"] += 1
                    elif is_malformed_encoded_password(pwd):
                        stats["malformed"] += 1
                    else:
                        if not dry_run:
                            obj.password = ensure_password_hashed(pwd)
                            to_update.append(obj)
                        stats["migrated"] += 1

                if to_update and not dry_run:
                    model_cls.objects.bulk_update(to_update, ["password"])

        mode = "DRY-RUN" if dry_run else "APPLIED"
        self.stdout.write(
            f"[{mode}] {label}: total={stats['total']}, already_hashed={stats['already_hashed']}, "
            f"{'to_migrate' if dry_run else 'migrated'}={stats['migrated']}, "
            f"malformed={stats['malformed']}, empty={stats['empty']}"
        )
        return stats

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        batch_size = max(1, options["batch_size"])
        verify = options["verify"]

        models_to_migrate = [
            (Employee, "Employee"),
            (Vendor, "Vendor"),
            (RegistrationRequest, "RegistrationRequest"),
        ]

        for model_cls, label in models_to_migrate:
            self._process_model(model_cls, label, dry_run=dry_run, batch_size=batch_size)

        if verify and not dry_run:
            self.stdout.write("Running post-migration verification...")
            for model_cls, label in models_to_migrate:
                self._process_model(model_cls, f"VERIFY {label}", dry_run=True, batch_size=batch_size)
