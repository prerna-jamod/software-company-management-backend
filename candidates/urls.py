from django.urls import path
from .views import (
    CandidateListCreateView,
    CandidateDetailView,
)

urlpatterns = [
    path("", CandidateListCreateView.as_view(), name="candidate-list"),
    path("<int:pk>/", CandidateDetailView.as_view(), name="candidate-detail"),
]
