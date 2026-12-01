from django.urls import path

from .views import CheckoutView, PlanDetailView, PlanListCreateView

app_name = "billing"

# Included under /api/v1/clubs/<club_slug>/plans/.
urlpatterns = [
    path("", PlanListCreateView.as_view(), name="plan-list"),
    path("<int:plan_id>/", PlanDetailView.as_view(), name="plan-detail"),
    path("<int:plan_id>/checkout/", CheckoutView.as_view(), name="plan-checkout"),
]
