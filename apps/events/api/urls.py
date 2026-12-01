from django.urls import path

from .views import (
    EventDetailView,
    EventListCreateView,
    EventRegistrationListView,
    MyRegistrationView,
)

app_name = "events"

# Included under /api/v1/clubs/<club_slug>/events/.
urlpatterns = [
    path("", EventListCreateView.as_view(), name="event-list"),
    path("<int:event_id>/", EventDetailView.as_view(), name="event-detail"),
    path(
        "<int:event_id>/registrations/",
        EventRegistrationListView.as_view(),
        name="registration-list",
    ),
    path("<int:event_id>/registration/", MyRegistrationView.as_view(), name="my-registration"),
]
