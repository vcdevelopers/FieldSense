"""Plan or create a reserved, synthetic CRM and inventory fixture set."""
from collections import Counter
from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, connections, transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from core.management.commands.seed_local_acceptance import (
    LOCAL_DATABASE, fixture_id, prompt_password, verify_local_database as verify_acceptance_database,
)
from core.models import Employee, Organization
from core.services.password_service import hash_raw_password
from crm.models import Customer, Distributor, DistributorLink, Lead, SalesExecutive, SalesTarget, Territory
from inventory.models import (
    Category, InventoryTransaction, Location, Product, PurchaseOrder, PurchaseOrderItem,
    StockLevel, UOM, Vendor, VendorProduct,
)
from inventory.serializers import VendorSerializer
from inventory.views import get_stock, record_transaction


OPENING_QUANTITY = 24
PURCHASE_QUANTITY = 6
STOCK_MODELS = (StockLevel, InventoryTransaction)


def verify_local_database():
    verify_acceptance_database()
    if list(connections) != ["default"] or settings.DATABASE_ROUTERS or LOCAL_DATABASE.stat().st_nlink != 1:
        raise CommandError("The fixture command requires a single unlinked local database with no routers.")


def acceptance_employee(domain, key, organization_id, role):
    account = Employee.objects.filter(
        pk=fixture_id(domain, key), email=f"{key}@{domain}", organization_id=organization_id,
        roleId__organization_id=organization_id, roleId__roleCode=role, roleId__activeStatus=True,
        roleId__is_deleted=False, accountStatus=True, is_deleted=False, is_global_admin=False,
    ).first()
    if account is None:
        raise CommandError(f"Missing or conflicting {key} fixture for {domain}.")
    return account


def tenant_records(tenant):
    domain = f"acceptance-{tenant}.example.test"
    org = fixture_id(domain, "organization")
    if not Organization.objects.filter(pk=org, domain=domain, is_deleted=False).exists():
        raise CommandError(f"The existing acceptance organization for {domain} is required.")
    admin = acceptance_employee(domain, "admin", org, "ADMIN")
    manager = acceptance_employee(domain, "manager", org, "MANAGER")
    employee = acceptance_employee(domain, "employee1", org, "EMPLOYEE")
    if employee.reportingManager != manager.pk:
        raise CommandError(f"Conflicting reporting relationship for {domain}.")

    def identifier(key):
        return fixture_id(domain, f"business:{key}")

    suffix = tenant.upper()
    source = identifier("source")
    destination = identifier("destination")
    product = identifier("product")
    vendor = identifier("vendor")
    territory = identifier("territory")
    distributor = identifier("distributor")
    purchase_order = identifier("purchase-order")
    vendor_email = f"vendor@{domain}"
    if Employee.objects.filter(email__iexact=vendor_email).exists():
        raise CommandError(f"Vendor email conflicts with an employee account in {domain}.")
    yield Distributor, Q(distributorId=f"ACCEPT-DIST-{suffix}"), dict(
        id=distributor, organization_id=org, distributorId=f"ACCEPT-DIST-{suffix}",
        firmName="Acceptance Distributor", proprietorName="Synthetic Proprietor",
        mobileNumber="0000000000", emailAddress=f"distributor@{domain}", panProprietor="SYNTHETIC",
        panFirm="SYNTHETIC", gstNumber="SYNTHETIC", dateOfBirth=date(1980, 1, 1),
        officeAddress="Synthetic address", currentAddress="Synthetic address", permanentAddress="Synthetic address",
        district="Acceptance District", state="Acceptance State", pincode="000000",
        typeOfFirm="Sole Proprietor", yearsOfEstablishment=1, yearsOfExperience=1,
        bankName="Synthetic Bank", accountNumber="SYNTHETIC", accountType="Current", depotLocation="Acceptance Depot",
    )
    yield Territory, Q(organization_id=org, name="Acceptance Territory"), dict(
        id=territory, organization_id=org, name="Acceptance Territory", region="North",
        district="Acceptance District", coverageArea="Acceptance Area",
        sales_employee_id=employee.pk, assignedSalesExecutiveId=employee.pk, linkedDistributorIds=[distributor],
    )
    yield SalesExecutive, Q(employeeId_id=employee.pk), dict(
        id=identifier("sales-profile"), employeeId_id=employee.pk, fullName=employee.fullName,
        role="Sales Executive", department="Sales", reportingManagerId=manager.pk,
        phone=employee.mobileNumber, email=employee.email, workMode="Field",
    )
    yield SalesTarget, Q(organization_id=org, employee_id=employee.pk, sales_territory_id=territory, period="2026-Q4"), dict(
        id=identifier("target"), organization_id=org, employee_id=employee.pk, employeeId=employee.pk,
        sales_territory_id=territory, territoryId=territory, productCategory="Seed", targetValue=1000, period="2026-Q4",
    )
    yield DistributorLink, Q(distributorId_id=distributor, sales_territory_id=territory), dict(
        id=identifier("link"), organization_id=org, distributorId_id=distributor, sales_territory_id=territory,
        assignedTerritoryId=territory, firmName="Acceptance Distributor", assignedSalesExecutiveIds=[employee.pk],
    )
    yield Lead, Q(organization_id=org, name="Acceptance Lead"), dict(
        id=identifier("lead"), organization_id=org, name="Acceptance Lead", company="Synthetic Buyer", source="Local acceptance",
    )
    yield Customer, Q(organization_id=org, name="Acceptance Customer"), dict(
        id=identifier("customer"), organization_id=org, name="Acceptance Customer", company="Synthetic Buyer",
        email=f"customer@{domain}", phone="0000000000", territory="Acceptance Territory",
    )
    yield Category, Q(organization_id=org, name="Acceptance Category"), dict(
        id=identifier("category"), organization_id=org, name="Acceptance Category", type="Physical",
    )
    yield UOM, Q(organization_id=org, shortCode="ACC-EA"), dict(
        id=identifier("uom"), organization_id=org, name="Acceptance Each", shortCode="ACC-EA",
    )
    yield Product, Q(productId=f"ACCEPT-PROD-{suffix}"), dict(
        id=product, organization_id=org, productId=f"ACCEPT-PROD-{suffix}", sku=f"ACCEPT-SKU-{suffix}",
        name="Acceptance Product", category=identifier("category"), uom=identifier("uom"),
        brand="Synthetic Brand", sellingPrice=25,
    )
    for pk, label in ((source, "Acceptance Source"), (destination, "Acceptance Destination")):
        yield Location, Q(organization_id=org, name=label), dict(
            id=pk, organization_id=org, name=label, type="Warehouse", address="Synthetic warehouse",
        )
    yield Vendor, Q(email__iexact=vendor_email), dict(
        id=vendor, organization_id=org, name="Acceptance Vendor", type="Distributor", email=vendor_email,
        contactPerson="Synthetic Contact", phone="0000000000", address="Synthetic address", gstId="SYNTHETIC",
        linkedWarehouse=source, createdBy_id=admin.pk, user_id=None,
    )
    yield VendorProduct, Q(vendorId=vendor, productId=product), dict(
        id=identifier("vendor-product"), organization_id=org, vendorId=vendor, productId=product,
        vendorSku=f"ACCEPT-VSKU-{suffix}", purchasePrice=15, minimumOrderQuantity=1,
    )
    yield PurchaseOrder, Q(poNumber=f"ACCEPT-PO-{suffix}"), dict(
        id=purchase_order, organization_id=org, poNumber=f"ACCEPT-PO-{suffix}",
        vendorId=vendor, locationId=source, createdBy=admin.pk,
        subtotal=PURCHASE_QUANTITY * 15, grandTotal=PURCHASE_QUANTITY * 15,
    )
    yield PurchaseOrderItem, Q(purchaseOrder_id=purchase_order, productId=product), dict(
        id=identifier("purchase-item"), purchaseOrder_id=purchase_order, productId=product,
        quantity=PURCHASE_QUANTITY, purchasePrice=15, lineTotal=PURCHASE_QUANTITY * 15,
    )
    bucket = dict(organization_id=org, productId=product, locationId=source, vendorId=None, batchNumber=None)
    yield StockLevel, Q(productId=product, locationId=source, vendorId__isnull=True, batchNumber__isnull=True), bucket
    reference = f"ACCEPT-OPEN-{suffix}"
    yield InventoryTransaction, Q(referenceNumber=reference), dict(
        organization_id=org, productId=product, locationId=source, batchNumber=None, referenceNumber=reference,
        transactionType="OPENING_STOCK", quantityIn=OPENING_QUANTITY, quantityOut=0,
        stockBefore=0, stockAfter=OPENING_QUANTITY, user=admin.pk,
    )


def plan():
    missing = []
    for tenant in ("a", "b"):
        stock_state = []
        for model, key, fields in tenant_records(tenant):
            if "id" in fields:
                key |= Q(pk=fields["id"])
            current = list(model.objects.using("default").filter(key).values(*fields)[:2])
            if model in STOCK_MODELS:
                stock_state.append(bool(current))
            if not current:
                missing.append((tenant, model, fields))
            elif current != [fields]:
                raise CommandError(f"Conflicting {model.__name__} fixture in organization {tenant.upper()}.")
            elif model is DistributorLink:
                assigned = set(DistributorLink.objects.get(pk=fields["id"]).sales_employees.values_list("pk", flat=True))
                if assigned != set(fields["assignedSalesExecutiveIds"]):
                    raise CommandError(f"Conflicting distributor sales assignment in organization {tenant.upper()}.")
        if any(stock_state) and not all(stock_state):
            raise CommandError(f"Incomplete opening stock and ledger pair in organization {tenant.upper()}.")
    return missing


def create_record(model, fields, password):
    values = fields.copy()
    if model is Vendor:
        values.update(password=hash_raw_password(password), status="Active")
    elif model is VendorProduct:
        values["status"] = "APPROVED"
    elif model is PurchaseOrder:
        values["status"] = "SENT_TO_VENDOR"
    elif model is StockLevel:
        stock = get_stock(fields["organization_id"], fields["productId"], fields["locationId"])
        stock.quantityAvailable = OPENING_QUANTITY
        stock.save(update_fields=["quantityAvailable", "lastUpdated"])
        return
    elif model is InventoryTransaction:
        stock = StockLevel.objects.get(
            organization_id=fields["organization_id"], productId=fields["productId"],
            locationId=fields["locationId"], vendorId__isnull=True, batchNumber__isnull=True,
        )
        record_transaction(stock, "OPENING_STOCK", fields["referenceNumber"], OPENING_QUANTITY, 0, fields["user"], receipt=True)
        return
    instance = model.objects.create(**values)
    if model is DistributorLink:
        instance.sales_employees.set(values["assignedSalesExecutiveIds"])


class Command(BaseCommand):
    help = "Plan or create synthetic CRM and Inventory fixtures. Defaults to dry-run."
    requires_migrations_checks = True

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true", help="Plan fixture creation without writes.")
        mode.add_argument("--apply", action="store_true", help="Create the missing fixtures.")

    def execute(self, *args, **options):
        verify_local_database()
        return super().execute(*args, **options)

    def report(self, label, records):
        counts = Counter((tenant, model.__name__) for tenant, model, _ in records)
        for tenant in ("a", "b"):
            total = sum(count for (key, _), count in counts.items() if key == tenant)
            entries = ", ".join(f"{name}={count}" for (key, name), count in sorted(counts.items()) if key == tenant)
            self.stdout.write(f"{label} organization {tenant.upper()}: {total} records" + (f" ({entries})" if entries else ""))

    def handle(self, *args, **options):
        missing = plan()
        self.report("Planned", missing)
        if not options["apply"] or not missing:
            self.stdout.write("No writes.")
            return
        vendors = [dict(email=fields["email"], fullName=fields["contactPerson"]) for _, model, fields in missing if model is Vendor]
        password = prompt_password(vendors) if vendors else None
        if password is not None:
            try:
                VendorSerializer().validate_password(password)
            except ValidationError as exc:
                raise CommandError("Set a unique synthetic vendor password.") from exc
        try:
            with transaction.atomic(using="default"):
                if plan() != missing:
                    raise CommandError("The fixture plan changed during password entry. Run dry-run again.")
                for _, model, fields in missing:
                    create_record(model, fields, password)
        except IntegrityError as exc:
            raise CommandError("Fixture creation conflicted and was rolled back.") from exc
        self.report("Created", missing)
