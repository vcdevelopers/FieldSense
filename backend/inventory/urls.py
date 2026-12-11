from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    CategoryViewSet, UOMViewSet, ProductViewSet,
    LocationViewSet, VendorViewSet, POSTerminalViewSet, POSAlertViewSet, ProductOrderViewSet,
    StockLevelViewSet, VendorProductViewSet, PurchaseOrderViewSet, GoodsReceiptViewSet,
    StockTransferViewSet, InventoryTransactionViewSet
)

router = DefaultRouter()
router.register(r'categories', CategoryViewSet)
router.register(r'uoms', UOMViewSet)
router.register(r'products', ProductViewSet)
router.register(r'locations', LocationViewSet)
router.register(r'vendors', VendorViewSet)
router.register(r'pos-terminals', POSTerminalViewSet)
router.register(r'pos-alerts', POSAlertViewSet)
router.register(r'orders', ProductOrderViewSet)
router.register(r'stock-levels', StockLevelViewSet)
router.register(r'vendor-products', VendorProductViewSet)
router.register(r'purchase-orders', PurchaseOrderViewSet)
router.register(r'goods-receipts', GoodsReceiptViewSet)
router.register(r'stock-transfers', StockTransferViewSet)
router.register(r'inventory-transactions', InventoryTransactionViewSet)

urlpatterns = [
    path('', include(router.urls)),
]
