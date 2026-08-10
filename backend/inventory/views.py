from rest_framework import viewsets
from rest_framework.decorators import action
from django.db.models import Q
from core.views import BaseTenantViewSet
from ops.models import Alert
from .models import Category, UOM, Product, Location, Vendor, POSTerminal, POSAlert, ProductOrder, StockLevel
from rest_framework.response import Response
from rest_framework import status
from .serializers import (
    CategorySerializer, UOMSerializer, ProductSerializer,
    LocationSerializer, VendorSerializer, POSTerminalSerializer, POSAlertSerializer, ProductOrderSerializer,
    StockLevelSerializer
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

class POSTerminalViewSet(BaseTenantViewSet):
    queryset = POSTerminal.objects.all()
    serializer_class = POSTerminalSerializer

class POSAlertViewSet(BaseTenantViewSet):
    queryset = POSAlert.objects.all()
    serializer_class = POSAlertSerializer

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
        try:
            quantity = int(request.data.get('quantity', 1))
        except ValueError:
            quantity = 1

        stock_qs = StockLevel.objects.filter(productId=product_id)
        if vendor_id:
            stock_qs = stock_qs.filter(vendorId=vendor_id)
        else:
            stock_qs = stock_qs.filter(vendorId__isnull=True)

        stock = stock_qs.first()

        if stock and stock.quantityAvailable >= quantity:
            # We have enough stock
            stock.quantityReserved += quantity
            stock.save()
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
            else:
                stock_qs = stock_qs.filter(vendorId__isnull=True)
            
            stock = stock_qs.first()
            if stock:
                stock.quantityAvailable = max(0, stock.quantityAvailable - instance.quantity)
                stock.quantityReserved = max(0, stock.quantityReserved - instance.quantity)
                stock.save()

        elif old_status != 'rejected' and new_status == 'rejected':
            stock_qs = StockLevel.objects.filter(productId=instance.productId)
            if instance.vendorId:
                stock_qs = stock_qs.filter(vendorId=instance.vendorId)
            else:
                stock_qs = stock_qs.filter(vendorId__isnull=True)
            
            stock = stock_qs.first()
            if stock:
                stock.quantityReserved = max(0, stock.quantityReserved - instance.quantity)
                stock.save()
        
        return response
