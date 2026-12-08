from django.contrib.auth.hashers import make_password
from django.db import models
from core.models import generate_uuid

class Category(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=200)
    parentCategory = models.CharField(max_length=50, blank=True, null=True)
    TYPE_CHOICES = (('Physical', 'Physical'), ('Service', 'Service'))
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    description = models.TextField(blank=True, null=True)
    STATUS_CHOICES = (('Active', 'Active'), ('Inactive', 'Inactive'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Active')
    linkedProducts = models.IntegerField(default=0)
    brochure = models.TextField(blank=True, null=True)
    createdAt = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

class UOM(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=100)
    shortCode = models.CharField(max_length=20)
    conversionFactor = models.FloatField(default=1.0)
    baseUnit = models.CharField(max_length=50, blank=True, null=True)
    isBaseUnit = models.BooleanField(default=True)
    inUse = models.BooleanField(default=False)
    STATUS_CHOICES = (('Active', 'Active'), ('Inactive', 'Inactive'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Active')
    createdAt = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

class Product(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    productId = models.CharField(max_length=50, unique=True)
    sku = models.CharField(max_length=100)
    barcode = models.CharField(max_length=100, blank=True, null=True)
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=50) # Link to Category ID
    brand = models.CharField(max_length=100)
    uom = models.CharField(max_length=50) # Link to UOM ID
    sellingPrice = models.FloatField()
    taxCategory = models.CharField(max_length=50, blank=True, null=True)
    trackInventory = models.BooleanField(default=True)
    allowDiscount = models.BooleanField(default=False)
    serialBatchTracking = models.BooleanField(default=False)
    expiryTracking = models.BooleanField(default=False)
    productImage = models.TextField(blank=True, null=True)
    brochure = models.TextField(blank=True, null=True)
    STATUS_CHOICES = (('Active', 'Active'), ('Inactive', 'Inactive'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Active')
    createdAt = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

class Location(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=200)
    TYPE_CHOICES = (('Warehouse', 'Warehouse'), ('Branch', 'Branch'), ('Van', 'Van'), ('Store', 'Store'))
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    address = models.TextField()
    geoCoordinates = models.CharField(max_length=100, blank=True, null=True)
    gpsEnabled = models.BooleanField(default=False)
    geoFenceEnabled = models.BooleanField(default=False)
    gpsRequired = models.BooleanField(default=False)
    maxCapacity = models.FloatField(default=0)
    currentUtilization = models.FloatField(default=0)
    STATUS_CHOICES = (('Active', 'Active'), ('Inactive', 'Inactive'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Active')
    createdAt = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

def unusable_vendor_password():
    return make_password(None)


class Vendor(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=200)
    TYPE_CHOICES = (('Distributor', 'Distributor'), ('Dealer', 'Dealer'), ('Reseller', 'Reseller'))
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    contactPerson = models.CharField(max_length=200)
    phone = models.CharField(max_length=20)
    email = models.EmailField()
    password = models.CharField(max_length=128, default=unusable_vendor_password)
    address = models.TextField()
    gstId = models.CharField(max_length=50)
    creditLimit = models.FloatField(default=0)
    paymentTerms = models.IntegerField(default=0) # Days
    linkedWarehouse = models.CharField(max_length=50) # Link to Location ID
    STATUS_CHOICES = (('Active', 'Active'), ('Inactive', 'Inactive'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Active')
    createdAt = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)
    user = models.OneToOneField('core.Employee', on_delete=models.CASCADE, related_name='vendor_profile', null=True, blank=True)
    createdBy = models.ForeignKey('core.Employee', on_delete=models.SET_NULL, related_name='vendors_created', null=True, blank=True)
    updatedBy = models.ForeignKey('core.Employee', on_delete=models.SET_NULL, related_name='vendors_updated', null=True, blank=True)

    def __str__(self):
        return self.name

class POSTerminal(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=200)
    location = models.CharField(max_length=200)
    TYPE_CHOICES = (('Web', 'Web'), ('Mobile', 'Mobile'), ('Hardware', 'Hardware'))
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    STATUS_CHOICES = (('online', 'online'), ('offline', 'offline'), ('syncing', 'syncing'), ('error', 'error'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES)
    lastSync = models.CharField(max_length=50)
    todayTransactions = models.IntegerField(default=0)
    todaySales = models.FloatField(default=0)
    errorCount = models.IntegerField(default=0)
    ipAddress = models.CharField(max_length=50)
    version = models.CharField(max_length=50)
    operator = models.CharField(max_length=100)

    def __str__(self):
        return self.name

class POSAlert(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    terminalId = models.CharField(max_length=50)
    terminalName = models.CharField(max_length=200)
    TYPE_CHOICES = (('error', 'error'), ('warning', 'warning'), ('info', 'info'))
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    message = models.TextField()
    timestamp = models.CharField(max_length=50)
    resolved = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.type} - {self.terminalName}"

class ProductOrder(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    employeeId = models.CharField(max_length=50, db_index=True)
    vendorId = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    locationId = models.CharField(max_length=50, blank=True, null=True, db_index=True)
    productId = models.CharField(max_length=50, db_index=True)
    quantity = models.IntegerField(default=1)
    totalPrice = models.FloatField()
    STATUS_CHOICES = (('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'))
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    requestDate = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Order {self.id} by {self.employeeId}'

class StockLevel(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    productId = models.CharField(max_length=50, db_index=True) # Link to Product ID
    locationId = models.CharField(max_length=50, blank=True, null=True, db_index=True) # Link to Location ID (Warehouse)
    vendorId = models.CharField(max_length=50, blank=True, null=True, db_index=True) # Link to Vendor ID (if vendor holds stock)
    quantityAvailable = models.IntegerField(default=0)
    quantityReserved = models.IntegerField(default=0)
    batchNumber = models.CharField(max_length=100, blank=True, null=True)
    manufacturingDate = models.DateField(blank=True, null=True)
    expiryDate = models.DateField(blank=True, null=True)
    lastUpdated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Stock for Product {self.productId} - Avail: {self.quantityAvailable}'

class VendorProduct(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    vendorId = models.CharField(max_length=50, db_index=True) # Link to Vendor ID
    productId = models.CharField(max_length=50, db_index=True) # Link to Product ID
    vendorSku = models.CharField(max_length=100, blank=True, null=True)
    purchasePrice = models.FloatField()
    minimumOrderQuantity = models.IntegerField(default=1)
    leadTimeDays = models.IntegerField(default=0)
    STATUS_CHOICES = (('DRAFT', 'Draft'), ('REQUESTED', 'Requested by Admin'), ('SUBMITTED', 'Submitted'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='DRAFT')
    rejectionReason = models.TextField(blank=True, null=True)
    createdAt = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'VendorProduct {self.productId} for Vendor {self.vendorId}'

class PurchaseOrder(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    poNumber = models.CharField(max_length=100, unique=True)
    vendorId = models.CharField(max_length=50, db_index=True) # Link to Vendor ID
    locationId = models.CharField(max_length=50, db_index=True) # Link to Location ID (Warehouse)
    expectedDeliveryDate = models.DateField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    subtotal = models.FloatField(default=0)
    taxTotal = models.FloatField(default=0)
    grandTotal = models.FloatField(default=0)
    STATUS_CHOICES = (
        ('DRAFT', 'Draft'), ('PENDING_APPROVAL', 'Pending Approval'),
        ('SENT_TO_VENDOR', 'Sent to Vendor'), ('CONFIRMED', 'Confirmed'),
        ('PARTIALLY_RECEIVED', 'Partially Received'), ('RECEIVED', 'Received'),
        ('CANCELLED', 'Cancelled')
    )
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='DRAFT')
    createdBy = models.CharField(max_length=50) # Link to Employee ID
    createdAt = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.poNumber

class PurchaseOrderItem(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    purchaseOrder = models.ForeignKey(PurchaseOrder, related_name='items', on_delete=models.CASCADE)
    productId = models.CharField(max_length=50) # Link to Product ID
    quantity = models.IntegerField()
    purchasePrice = models.FloatField()
    tax = models.FloatField(default=0)
    lineTotal = models.FloatField(default=0)

class GoodsReceipt(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    grnNumber = models.CharField(max_length=100, unique=True)
    purchaseOrder = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE)
    receivedBy = models.CharField(max_length=50) # Link to Employee ID
    vehicleReference = models.CharField(max_length=100, blank=True, null=True)
    invoiceNumber = models.CharField(max_length=100, blank=True, null=True)
    remarks = models.TextField(blank=True, null=True)
    createdAt = models.DateTimeField(auto_now_add=True)

class GoodsReceiptItem(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    goodsReceipt = models.ForeignKey(GoodsReceipt, related_name='items', on_delete=models.CASCADE)
    productId = models.CharField(max_length=50) # Link to Product ID
    batchNumber = models.CharField(max_length=100, blank=True, null=True)
    orderedQuantity = models.IntegerField()
    receivedQuantity = models.IntegerField(default=0)
    acceptedQuantity = models.IntegerField(default=0)
    rejectedQuantity = models.IntegerField(default=0)
    manufacturingDate = models.DateField(blank=True, null=True)
    expiryDate = models.DateField(blank=True, null=True)

class StockTransfer(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    transferNumber = models.CharField(max_length=100, unique=True)
    sourceLocationId = models.CharField(max_length=50) # Link to Location ID
    destinationLocationId = models.CharField(max_length=50) # Link to Location ID
    STATUS_CHOICES = (
        ('DRAFT', 'Draft'), ('REQUESTED', 'Requested'), ('APPROVED', 'Approved'),
        ('IN_TRANSIT', 'In Transit'), ('RECEIVED', 'Received'), ('CANCELLED', 'Cancelled')
    )
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='DRAFT')
    requestedBy = models.CharField(max_length=50) # Link to Employee ID
    createdAt = models.DateTimeField(auto_now_add=True)
    updatedAt = models.DateTimeField(auto_now=True)

class StockTransferItem(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    stockTransfer = models.ForeignKey(StockTransfer, related_name='items', on_delete=models.CASCADE)
    productId = models.CharField(max_length=50) # Link to Product ID
    batchNumber = models.CharField(max_length=100, blank=True, null=True)
    quantity = models.IntegerField()

class InventoryTransaction(models.Model):
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE, null=True, blank=True)
    date = models.DateTimeField(auto_now_add=True)
    locationId = models.CharField(max_length=50, db_index=True) # Link to Location ID
    productId = models.CharField(max_length=50, db_index=True) # Link to Product ID
    batchNumber = models.CharField(max_length=100, blank=True, null=True)
    TRANSACTION_TYPES = (
        ('OPENING_STOCK', 'Opening Stock'), ('PURCHASE_RECEIPT', 'Purchase Receipt'),
        ('SALES', 'Sales'), ('ORDER_RESERVATION', 'Order Reservation'),
        ('ORDER_RELEASE', 'Order Release'), ('TRANSFER_IN', 'Transfer In'),
        ('TRANSFER_OUT', 'Transfer Out'), ('DAMAGE', 'Damage'),
        ('EXPIRY', 'Expiry'), ('RETURN_IN', 'Return In'),
        ('RETURN_OUT', 'Return Out'), ('ADJUSTMENT_IN', 'Adjustment In'),
        ('ADJUSTMENT_OUT', 'Adjustment Out')
    )
    transactionType = models.CharField(max_length=50, choices=TRANSACTION_TYPES)
    referenceNumber = models.CharField(max_length=100, blank=True, null=True) # GRN/PO/Order Number
    quantityIn = models.IntegerField(default=0)
    quantityOut = models.IntegerField(default=0)
    stockBefore = models.IntegerField(default=0)
    stockAfter = models.IntegerField(default=0)
    user = models.CharField(max_length=50) # Link to Employee/Vendor ID
    remarks = models.TextField(blank=True, null=True)
