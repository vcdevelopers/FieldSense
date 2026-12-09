from django.urls import re_path

from core.feature_availability import feature_temporarily_unavailable

urlpatterns = [
    re_path(r"^.*$", feature_temporarily_unavailable, {"feature": "Inventory"}),
]
