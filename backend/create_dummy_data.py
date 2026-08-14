import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from inventory.models import Category, UOM, Product, Location, Vendor, VendorProduct, PurchaseOrder, PurchaseOrderItem
from core.models import Employee, Organization
import uuid
from django.utils import timezone
import datetime

# Get organization (just use first or none)
org = Organization.objects.first()

# Get Vendor
vendor = Vendor.objects.filter(email='Hanif@gmail.com').first()
if not vendor:
    vendor = Vendor.objects.first()
    if not vendor:
        print("No vendor found to link data to.")
        exit()

# 1. Location
loc, _ = Location.objects.get_or_create(
    id='LOC-001',
    defaults={
        'name': 'Central Warehouse',
        'type': 'Warehouse',
        'address': '123 Main St',
        'status': 'Active',
        'organization': org
    }
)

# 2. Category
cat, _ = Category.objects.get_or_create(
    id='CAT-SEEDS',
    defaults={
        'name': 'Seeds',
        'type': 'Physical',
        'status': 'Active',
        'organization': org
    }
)


# 3. UOM
uom, _ = UOM.objects.get_or_create(
    id='UOM-BAG',
    defaults={
        'name': 'Bags',
        'symbol': 'Bag',
        'type': 'Unit',
        'status': 'Active',
        'organization': org
    }
)

# 4. Product
prod, _ = Product.objects.get_or_create(
    id='PROD-WHT-001',
    defaults={
        'productId': 'WHT-50-AGR',
        'name': 'Premium Wheat Seeds (50kg)',
        'sku': 'WHT-50-AGR',
        'category': cat.id,
        'uom': uom.id,
        'sellingPrice': 2500,
        'trackInventory': True,
        'status': 'Active',
        'organization': org
    }
)

# 5. Vendor Product (Proposal / Approved Product)
vp, _ = VendorProduct.objects.get_or_create(
    vendorId=vendor.id,
    productId=prod.productId,
    defaults={
        'id': f"vp-{uuid.uuid4().hex[:8]}",
        'vendorSku': 'AGR-WHT-001',
        'purchasePrice': 2300,
        'minimumOrderQuantity': 50,
        'leadTimeDays': 3,
        'status': 'APPROVED',
        'organization': org
    }
)

# 6. Purchase Order
po, created = PurchaseOrder.objects.get_or_create(
    poNumber='PO-2026-0001',
    defaults={
        'id': f"po-{uuid.uuid4().hex[:8]}",
        'vendorId': vendor.id,
        'locationId': loc.id,
        'expectedDeliveryDate': (timezone.now() + datetime.timedelta(days=7)).date(),
        'status': 'SENT_TO_VENDOR',
        'subtotal': 230000,
        'taxTotal': 0,
        'grandTotal': 230000,
        'createdBy': vendor.user.employeeId if vendor.user else 'Admin',
        'organization': org
    }
)

if created:
    PurchaseOrderItem.objects.create(
        id=f"poi-{uuid.uuid4().hex[:8]}",
        purchaseOrder=po,
        productId=prod.productId,
        quantity=100,
        purchasePrice=2300,
        tax=0,
        lineTotal=230000
    )

print(f"Successfully created dummy data for Vendor: {vendor.name} ({vendor.email})")
print("1 Category, 1 UOM, 1 Location, 1 Product, 1 VendorProduct, 1 Purchase Order created!")