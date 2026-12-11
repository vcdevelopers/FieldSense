from core.views import BaseTenantViewSet
from .models import Distributor, Territory, SalesExecutive, SalesTarget, DistributorLink, Lead, Customer
from .serializers import (
    DistributorSerializer, TerritorySerializer, SalesExecutiveSerializer,
    SalesTargetSerializer, DistributorLinkSerializer, LeadSerializer, CustomerSerializer
)

class DistributorViewSet(BaseTenantViewSet):
    queryset = Distributor.objects.all()
    serializer_class = DistributorSerializer

class TerritoryViewSet(BaseTenantViewSet):
    queryset = Territory.objects.all()
    serializer_class = TerritorySerializer

class SalesExecutiveViewSet(BaseTenantViewSet):
    queryset = SalesExecutive.objects.all()
    serializer_class = SalesExecutiveSerializer

class SalesTargetViewSet(BaseTenantViewSet):
    queryset = SalesTarget.objects.all()
    serializer_class = SalesTargetSerializer

class DistributorLinkViewSet(BaseTenantViewSet):
    queryset = DistributorLink.objects.all()
    serializer_class = DistributorLinkSerializer

class LeadViewSet(BaseTenantViewSet):
    queryset = Lead.objects.all()
    serializer_class = LeadSerializer

class CustomerViewSet(BaseTenantViewSet):
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
