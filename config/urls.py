from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.billing.api.views import StripeWebhookView

api_v1_patterns: list[URLPattern | URLResolver] = [
    path("auth/", include("apps.accounts.api.urls")),
    path("clubs/", include("apps.clubs.api.urls")),
    path("clubs/<slug:club_slug>/plans/", include("apps.billing.api.urls")),
    path("clubs/<slug:club_slug>/events/", include("apps.events.api.urls")),
    path("billing/webhooks/stripe/", StripeWebhookView.as_view(), name="stripe-webhook"),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1_patterns)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]
