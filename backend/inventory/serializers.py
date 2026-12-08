from rest_framework import serializers
from .models import (
    Category, UOM, Product, Location, Vendor, POSTerminal, POSAlert, ProductOrder, StockLevel,
    VendorProduct, PurchaseOrder, PurchaseOrderItem, GoodsReceipt, GoodsReceiptItem,
    StockTransfer, StockTransferItem, InventoryTransaction
)

class InventorySerializer(serializers.ModelSerializer):
    def get_fields(self):
        fields = super().get_fields()
        view = self.context.get("view")
        if view is not None and "purchaseOrder" in fields and fields["purchaseOrder"].queryset is not None:
            fields["purchaseOrder"].queryset = fields["purchaseOrder"].queryset.filter(
                organization_id=view.ctx.organization_id,
            )
        if "organization" in fields:
            fields["organization"].read_only = True
            fields["organization"].required = False
        return fields


class CategorySerializer(InventorySerializer):
    class Meta:
        model = Category
        fields = '__all__'

class UOMSerializer(InventorySerializer):
    class Meta:
        model = UOM
        fields = '__all__'

class ProductSerializer(InventorySerializer):
    class Meta:
        model = Product
        fields = '__all__'

class LocationSerializer(InventorySerializer):
    class Meta:
        model = Location
        fields = '__all__'

class BookingLocationSerializer(InventorySerializer):
    class Meta:
        model = Location
        fields = ("id", "name", "type", "status")


class VendorSerializer(InventorySerializer):
    class Meta:
        model = Vendor
        fields = '__all__'
        read_only_fields = ("user", "createdBy", "updatedBy")
        extra_kwargs = {'password': {'write_only': True, 'required': False, 'trim_whitespace': False}}

    def validate_password(self, value):
        if len(value) < 8 or value == "Vendor@123":
            raise serializers.ValidationError("Set a unique password of at least eight characters.")
        return value


class BookingVendorSerializer(InventorySerializer):
    class Meta:
        model = Vendor
        fields = ("id", "name", "linkedWarehouse", "status")


class POSTerminalSerializer(InventorySerializer):
    class Meta:
        model = POSTerminal
        fields = '__all__'

class POSAlertSerializer(InventorySerializer):
    class Meta:
        model = POSAlert
        fields = '__all__'

class ProductOrderSerializer(InventorySerializer):
    quantity = serializers.IntegerField(min_value=1)

    class Meta:
        model = ProductOrder
        fields = '__all__'
        read_only_fields = ("employeeId", "totalPrice")

class StockLevelSerializer(InventorySerializer):
    class Meta:
        model = StockLevel
        fields = '__all__'
        read_only_fields = ('quantityReserved',)

class VendorProductSerializer(InventorySerializer):
    class Meta:
        model = VendorProduct
        fields = '__all__'
        extra_kwargs = {'vendorId': {'required': False}}

class PurchaseOrderItemSerializer(InventorySerializer):
    class Meta:
        model = PurchaseOrderItem
        fields = '__all__'
        read_only_fields = ("purchaseOrder",)

class PurchaseOrderSerializer(InventorySerializer):
    items = PurchaseOrderItemSerializer(many=True, read_only=True)
    class Meta:
        model = PurchaseOrder
        fields = '__all__'
        read_only_fields = ("createdBy",)

class GoodsReceiptItemSerializer(InventorySerializer):
    class Meta:
        model = GoodsReceiptItem
        fields = '__all__'
        read_only_fields = ("goodsReceipt",)

class GoodsReceiptSerializer(InventorySerializer):
    items = GoodsReceiptItemSerializer(many=True, read_only=True)
    class Meta:
        model = GoodsReceipt
        fields = '__all__'
        read_only_fields = ("receivedBy",)

class StockTransferItemSerializer(InventorySerializer):
    class Meta:
        model = StockTransferItem
        fields = '__all__'
        read_only_fields = ("stockTransfer",)

class StockTransferSerializer(InventorySerializer):
    items = StockTransferItemSerializer(many=True, read_only=True)
    class Meta:
        model = StockTransfer
        fields = '__all__'
        read_only_fields = ("requestedBy",)

class InventoryTransactionSerializer(InventorySerializer):
    class Meta:
        model = InventoryTransaction
        fields = '__all__'
