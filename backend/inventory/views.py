from rest_framework import viewsets
from rest_framework.decorators import action
from django.db.models import Q
from core.views import BaseTenantViewSet
from ops.models import Alert
from .models import (
    Category, UOM, Product, Location, Vendor, POSTerminal, POSAlert, ProductOrder, StockLevel,
    VendorProduct, PurchaseOrder, PurchaseOrderItem, GoodsReceipt, GoodsReceiptItem,
    StockTransfer, StockTransferItem, InventoryTransaction
)
from rest_framework.response import Response
from rest_framework import status
from .serializers import (
    CategorySerializer, UOMSerializer, ProductSerializer,
    LocationSerializer, VendorSerializer, POSTerminalSerializer, POSAlertSerializer, ProductOrderSerializer,
    StockLevelSerializer, VendorProductSerializer, PurchaseOrderSerializer, GoodsReceiptSerializer,
    StockTransferSerializer, InventoryTransactionSerializer
)

class CategoryViewSet(BaseTenantViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer

class UOMViewSet(BaseTenantViewSet):
    queryset = UOM.objects.all()
    serializer_class = UOMSerializer

class ProductViewSet(BaseTenantViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer

class LocationViewSet(BaseTenantViewSet):
    queryset = Location.objects.all()
    serializer_class = LocationSerializer

class VendorViewSet(BaseTenantViewSet):
    queryset = Vendor.objects.all()
    serializer_class = VendorSerializer
    filterset_fields = ['user', 'status']

    def get_queryset(self):
        qs = super().get_queryset()
        user_id = self.request.query_params.get('user')
        if user_id:
            qs = qs.filter(user_id=user_id)
        return qs

    def perform_create(self, serializer):
        from django.db import transaction
        from core.models import Employee, Role, UserPermission
        from django.utils import timezone
        
        with transaction.atomic():
            vendor = serializer.save()
            
            # Fetch or create VENDOR role
            vendor_role, _ = Role.objects.get_or_create(roleCode='VENDOR', defaults={
                'roleName': 'Vendor',
                'roleType': 'Vendor',
                'defaultDashboard': 'vendor',
                'rolePriority': 2
            })
            
            password = self.request.data.get('password') or 'Vendor@123'
            
            emp_email = vendor.email
            if not emp_email:
                import uuid
                emp_email = f"vendor_{uuid.uuid4().hex[:8]}@example.com"
                vendor.email = emp_email
            
            # Ensure email doesn't already exist for an employee
            if Employee.objects.filter(email=emp_email).exists():
                from rest_framework.exceptions import ValidationError
                raise ValidationError({"email": ["An account with this email already exists."]})
            
            # Create Employee account for Vendor
            emp = Employee.objects.create(
                organization=vendor.organization,
                fullName=vendor.contactPerson or vendor.name,
                email=emp_email,
                mobileNumber=vendor.phone or '0000000000',
                password=password,
                roleId=vendor_role,
                designation='Vendor User',
                joiningDate=timezone.now().date(),
                accountStatus=(vendor.status == 'Active')
            )
            
            # Track who created the vendor
            user_id = self.request.headers.get('X-User-Id')
            if user_id and user_id != 'admin':
                try:
                    creator = Employee.objects.get(id=user_id)
                    vendor.createdBy = creator
                except Employee.DoesNotExist:
                    pass
            
            vendor.user = emp
            vendor.save()
            
            # Default permissions for VENDOR
            default_modules = ['dashboard', 'vendor_profile', 'vendor_products', 'purchase_orders', 'deliveries', 'invoices', 'notifications']
            for mod in default_modules:
                UserPermission.objects.create(
                    organization=vendor.organization,
                    employeeId=emp,
                    module=mod,
                    view=True,
                    create=(mod in ['vendor_profile', 'vendor_products', 'deliveries', 'invoices']),
                    edit=(mod in ['vendor_profile', 'vendor_products']),
                )

    def perform_update(self, serializer):
        from django.db import transaction
        with transaction.atomic():
            vendor = serializer.save()
            if vendor.user:
                emp = vendor.user
                emp.fullName = vendor.contactPerson or vendor.name
                if vendor.email:
                    from core.models import Employee
                    if Employee.objects.filter(email=vendor.email).exclude(pk=emp.pk).exists():
                        from rest_framework.exceptions import ValidationError
                        raise ValidationError({"email": ["An account with this email already exists."]})
                    emp.email = vendor.email
                
                # Check if password was provided in the update payload
                password = self.request.data.get('password')
                if password and password.strip():
                    # Usually password should be hashed, but keeping with the current implementation which uses plain strings or handles hashing elsewhere
                    emp.password = password
                    vendor.password = password
                    vendor.save(update_fields=['password'])
                    
                emp.mobileNumber = vendor.phone or emp.mobileNumber
                emp.accountStatus = (vendor.status == 'Active')
                emp.save()

class POSTerminalViewSet(BaseTenantViewSet):
    queryset = POSTerminal.objects.all()
    serializer_class = POSTerminalSerializer

class PurchaseOrderViewSet(BaseTenantViewSet):
    queryset = PurchaseOrder.objects.all()
    serializer_class = PurchaseOrderSerializer
    filterset_fields = ['poNumber', 'vendorId', 'locationId', 'status']

    def create(self, request, *args, **kwargs):
        items_data = request.data.pop('items', [])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        po = serializer.save()

        for item_data in items_data:
            PurchaseOrderItem.objects.create(purchaseOrder=po, **item_data)
            
        serializer = self.get_serializer(po)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

class StockTransferViewSet(BaseTenantViewSet):
    queryset = StockTransfer.objects.all()
    serializer_class = StockTransferSerializer
    filterset_fields = ['transferNumber', 'sourceLocationId', 'destinationLocationId', 'status']

    def create(self, request, *args, **kwargs):
        items_data = request.data.pop('items', [])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        transfer = serializer.save()

        for item_data in items_data:
            StockTransferItem.objects.create(stockTransfer=transfer, **item_data)
            
        serializer = self.get_serializer(transfer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        transfer = self.get_object()
        old_status = transfer.status
        new_status = request.data.get('status', old_status)
        
        response = super().update(request, *args, **kwargs)
        transfer.refresh_from_db()
        
        if old_status != 'APPROVED' and new_status == 'APPROVED':
            # Deduct from source
            for item in transfer.items.all():
                stock, _ = StockLevel.objects.get_or_create(
                    organization=transfer.organization,
                    productId=item.productId,
                    locationId=transfer.sourceLocationId,
                    batchNumber=item.batchNumber,
                    defaults={'quantityAvailable': 0, 'quantityReserved': 0}
                )
                stock_before = stock.quantityAvailable
                stock.quantityAvailable = max(0, stock.quantityAvailable - item.quantity)
                stock.save()
                
                InventoryTransaction.objects.create(
                    organization=transfer.organization,
                    locationId=transfer.sourceLocationId,
                    productId=item.productId,
                    batchNumber=item.batchNumber,
                    transactionType='TRANSFER_OUT',
                    referenceNumber=transfer.transferNumber,
                    quantityIn=0,
                    quantityOut=item.quantity,
                    stockBefore=stock_before,
                    stockAfter=stock.quantityAvailable,
                    user=request.user.email if hasattr(request, 'user') else transfer.requestedBy,
                    remarks=f"Transfer to {transfer.destinationLocationId}"
                )
                
        elif old_status != 'RECEIVED' and new_status == 'RECEIVED':
            # Add to destination
            for item in transfer.items.all():
                stock, _ = StockLevel.objects.get_or_create(
                    organization=transfer.organization,
                    productId=item.productId,
                    locationId=transfer.destinationLocationId,
                    batchNumber=item.batchNumber,
                    defaults={'quantityAvailable': 0, 'quantityReserved': 0}
                )
                stock_before = stock.quantityAvailable
                stock.quantityAvailable += item.quantity
                stock.save()
                
                InventoryTransaction.objects.create(
                    organization=transfer.organization,
                    locationId=transfer.destinationLocationId,
                    productId=item.productId,
                    batchNumber=item.batchNumber,
                    transactionType='TRANSFER_IN',
                    referenceNumber=transfer.transferNumber,
                    quantityIn=item.quantity,
                    quantityOut=0,
                    stockBefore=stock_before,
                    stockAfter=stock.quantityAvailable,
                    user=request.user.email if hasattr(request, 'user') else transfer.requestedBy,
                    remarks=f"Transfer from {transfer.sourceLocationId}"
                )
                
        return response

class POSAlertViewSet(BaseTenantViewSet):
    queryset = POSAlert.objects.all()
    serializer_class = POSAlertSerializer

class GoodsReceiptViewSet(BaseTenantViewSet):
    queryset = GoodsReceipt.objects.all()
    serializer_class = GoodsReceiptSerializer
    filterset_fields = ['grnNumber', 'purchaseOrder']

    def create(self, request, *args, **kwargs):
        items_data = request.data.pop('items', [])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        grn = serializer.save()

        # Update PO status
        po = grn.purchaseOrder
        po.status = 'PARTIALLY_RECEIVED' # Simplification
        po.save()

        for item_data in items_data:
            item = GoodsReceiptItem.objects.create(
                goodsReceipt=grn,
                **item_data
            )
            if item.acceptedQuantity > 0:
                # 1. Update Stock Level
                stock, _ = StockLevel.objects.get_or_create(
                    organization=grn.organization,
                    productId=item.productId,
                    locationId=po.locationId,
                    batchNumber=item.batchNumber,
                    defaults={'quantityAvailable': 0, 'quantityReserved': 0}
                )
                
                if item.manufacturingDate:
                    stock.manufacturingDate = item.manufacturingDate
                if item.expiryDate:
                    stock.expiryDate = item.expiryDate
                
                stock_before = stock.quantityAvailable
                stock.quantityAvailable += item.acceptedQuantity
                stock.save()

                # 2. Create Inventory Transaction
                InventoryTransaction.objects.create(
                    organization=grn.organization,
                    locationId=po.locationId,
                    productId=item.productId,
                    batchNumber=item.batchNumber,
                    transactionType='PURCHASE_RECEIPT',
                    referenceNumber=grn.grnNumber,
                    quantityIn=item.acceptedQuantity,
                    quantityOut=0,
                    stockBefore=stock_before,
                    stockAfter=stock.quantityAvailable,
                    user=grn.receivedBy,
                    remarks=f"Received against PO {po.poNumber}"
                )

        # Refresh to get nested items
        serializer = self.get_serializer(grn)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

class StockLevelViewSet(BaseTenantViewSet):
    queryset = StockLevel.objects.all()
    serializer_class = StockLevelSerializer
    filterset_fields = ['productId', 'vendorId', 'locationId']

    @action(detail=False, methods=['post'])
    def add_stock(self, request):
        product_id = request.data.get('productId')
        vendor_id = request.data.get('vendorId')
        location_id = request.data.get('locationId')
        try:
            quantity = int(request.data.get('quantityToAdd', 0))
        except ValueError:
            quantity = 0

        if not product_id or not location_id or quantity <= 0:
            return Response({"error": "Invalid product, location, or quantity"}, status=status.HTTP_400_BAD_REQUEST)

        org_id = request.headers.get('X-Organization-Id')
        
        # Build query
        query = Q(productId=product_id, locationId=location_id)
        if vendor_id and vendor_id != 'none':
            query &= Q(vendorId=vendor_id)
        else:
            vendor_id = None
            query &= Q(vendorId__isnull=True)
            
        if org_id and org_id != 'null':
            query &= Q(organization_id=org_id)

        stock = StockLevel.objects.filter(query).first()
        
        if stock:
            stock.quantityAvailable += quantity
            stock.save()
        else:
            # Need to create it. We must get the Organization instance
            from core.models import Organization
            org = None
            if org_id and org_id != 'null':
                try:
                    org = Organization.objects.get(id=org_id)
                except Organization.DoesNotExist:
                    pass
            stock = StockLevel.objects.create(
                organization=org,
                productId=product_id,
                vendorId=vendor_id if vendor_id else None,
                locationId=location_id,
                quantityAvailable=quantity,
                quantityReserved=0
            )
            
        return Response(StockLevelSerializer(stock).data, status=status.HTTP_200_OK)

class ProductOrderViewSet(BaseTenantViewSet):
    queryset = ProductOrder.objects.all()
    serializer_class = ProductOrderSerializer

    def create(self, request, *args, **kwargs):
        product_id = request.data.get('productId')
        vendor_id = request.data.get('vendorId')
        location_id = request.data.get('locationId')
        try:
            quantity = int(request.data.get('quantity', 1))
        except ValueError:
            quantity = 1

        stock_qs = StockLevel.objects.filter(productId=product_id)
        if vendor_id:
            stock_qs = stock_qs.filter(vendorId=vendor_id)
        if location_id:
            stock_qs = stock_qs.filter(locationId=location_id)

        # Calculate total available
        total_available = sum([s.quantityAvailable - s.quantityReserved for s in stock_qs])

        if total_available >= quantity:
            # Distribute reservation
            remaining = quantity
            for stock in stock_qs:
                if remaining <= 0:
                    break
                avail = stock.quantityAvailable - stock.quantityReserved
                if avail > 0:
                    reserve = min(avail, remaining)
                    stock.quantityReserved += reserve
                    stock.save()
                    remaining -= reserve
                    
                    InventoryTransaction.objects.create(
                        organization=stock.organization,
                        locationId=stock.locationId,
                        productId=stock.productId,
                        batchNumber=stock.batchNumber,
                        transactionType='ORDER_RESERVATION',
                        referenceNumber=f"Order by {request.data.get('employeeId', 'Unknown')}",
                        quantityIn=0,
                        quantityOut=0,
                        stockBefore=stock.quantityAvailable,
                        stockAfter=stock.quantityAvailable,
                        user=request.data.get('employeeId', 'Unknown'),
                        remarks=f"Reserved {reserve} units"
                    )
            
            return super().create(request, *args, **kwargs)
        else:
            return Response(
                {"detail": "Insufficient stock available for this product."}, 
                status=status.HTTP_400_BAD_REQUEST
            )

    def perform_create(self, serializer):
        super().perform_create(serializer)
        instance = serializer.instance
        Alert.objects.create(
            type='new_order',
            message=f"New product order placed by Employee {instance.employeeId}.",
            severity='medium',
            relatedEntityId=instance.employeeId,
            relatedEntityType='employee'
        )

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        old_status = instance.status.lower() if instance.status else ''
        
        response = super().update(request, *args, **kwargs)
        
        instance.refresh_from_db()
        new_status = instance.status.lower() if instance.status else ''

        if old_status != 'approved' and new_status == 'approved':
            stock_qs = StockLevel.objects.filter(productId=instance.productId)
            if instance.vendorId:
                stock_qs = stock_qs.filter(vendorId=instance.vendorId)
            if instance.locationId:
                stock_qs = stock_qs.filter(locationId=instance.locationId)
            
            # Distribute fulfillment across stocks that have reservations first
            remaining = instance.quantity
            
            # First try to fulfill from reserved stock
            for stock in sorted(stock_qs, key=lambda s: s.quantityReserved, reverse=True):
                if remaining <= 0:
                    break
                if stock.quantityReserved > 0:
                    fulfill = min(stock.quantityReserved, remaining)
                    stock_before = stock.quantityAvailable
                    stock.quantityAvailable = max(0, stock.quantityAvailable - fulfill)
                    stock.quantityReserved = max(0, stock.quantityReserved - fulfill)
                    stock.save()
                    remaining -= fulfill
                    
                    InventoryTransaction.objects.create(
                        organization=stock.organization,
                        locationId=stock.locationId,
                        productId=stock.productId,
                        batchNumber=stock.batchNumber,
                        transactionType='SALES',
                        referenceNumber=f"Order {instance.id}",
                        quantityIn=0,
                        quantityOut=fulfill,
                        stockBefore=stock_before,
                        stockAfter=stock.quantityAvailable,
                        user=request.user.email if hasattr(request, 'user') else 'Admin',
                        remarks=f"Order Approved/Dispatched"
                    )

            # If still remaining, fulfill from available stock
            for stock in stock_qs:
                if remaining <= 0:
                    break
                avail = stock.quantityAvailable - stock.quantityReserved
                if avail > 0:
                    fulfill = min(avail, remaining)
                    stock_before = stock.quantityAvailable
                    stock.quantityAvailable = max(0, stock.quantityAvailable - fulfill)
                    stock.save()
                    remaining -= fulfill
                    
                    InventoryTransaction.objects.create(
                        organization=stock.organization,
                        locationId=stock.locationId,
                        productId=stock.productId,
                        batchNumber=stock.batchNumber,
                        transactionType='SALES',
                        referenceNumber=f"Order {instance.id}",
                        quantityIn=0,
                        quantityOut=fulfill,
                        stockBefore=stock_before,
                        stockAfter=stock.quantityAvailable,
                        user=request.user.email if hasattr(request, 'user') else 'Admin',
                        remarks=f"Order Approved/Dispatched (Unreserved)"
                    )
            
            # Check for out of stock alerts
            for stock in stock_qs:
                if stock.quantityAvailable == 0:
                    Alert.objects.get_or_create(
                        type='stock_alert',
                        relatedEntityId=stock.productId,
                        defaults={
                            'message': f"Alert: Product {stock.productId} is now OUT OF STOCK in Warehouse {stock.locationId}.",
                            'severity': 'high',
                            'relatedEntityType': 'product'
                        }
                    )

        elif old_status != 'rejected' and new_status == 'rejected':
            stock_qs = StockLevel.objects.filter(productId=instance.productId)
            if instance.vendorId:
                stock_qs = stock_qs.filter(vendorId=instance.vendorId)
            if instance.locationId:
                stock_qs = stock_qs.filter(locationId=instance.locationId)
            
            remaining = instance.quantity
            for stock in sorted(stock_qs, key=lambda s: s.quantityReserved, reverse=True):
                if remaining <= 0:
                    break
                if stock.quantityReserved > 0:
                    release = min(stock.quantityReserved, remaining)
                    stock.quantityReserved = max(0, stock.quantityReserved - release)
                    stock.save()
                    remaining -= release
                    
                    InventoryTransaction.objects.create(
                        organization=stock.organization,
                        locationId=stock.locationId,
                        productId=stock.productId,
                        batchNumber=stock.batchNumber,
                        transactionType='ORDER_RELEASE',
                        referenceNumber=f"Order {instance.id}",
                        quantityIn=0,
                        quantityOut=0,
                        stockBefore=stock.quantityAvailable,
                        stockAfter=stock.quantityAvailable,
                        user=request.user.email if hasattr(request, 'user') else 'Admin',
                        remarks=f"Released {release} units"
                    )
        
        return response

class VendorProductViewSet(BaseTenantViewSet):
    queryset = VendorProduct.objects.all()
    serializer_class = VendorProductSerializer
    filterset_fields = ['vendorId', 'productId', 'status']

class InventoryTransactionViewSet(BaseTenantViewSet):
    queryset = InventoryTransaction.objects.all()
    serializer_class = InventoryTransactionSerializer
    filterset_fields = ['locationId', 'productId', 'batchNumber', 'transactionType', 'date']
