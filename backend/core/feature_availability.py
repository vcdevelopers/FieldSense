from django.http import JsonResponse


def feature_temporarily_unavailable(request, feature):
    return JsonResponse(
        {
            "detail": f"{feature} is temporarily unavailable pending a separate review.",
            "code": "feature_temporarily_unavailable",
        },
        status=503,
    )
