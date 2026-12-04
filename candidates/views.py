from rest_framework import generics, filters, status
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from .models import Candidate
from .serializers import CandidateSerializer


class CandidateListCreateView(generics.ListCreateAPIView):
    queryset = Candidate.objects.all().order_by("-id")
    serializer_class = CandidateSerializer

    filter_backends = [
        filters.SearchFilter,
        DjangoFilterBackend,
    ]

    search_fields = [
        "candidate_name",
        "email",
        "applied_for",
    ]

    filterset_fields = ["status"]


class CandidateListCreateView(generics.ListCreateAPIView):
    queryset = Candidate.objects.all().order_by("-id")
    serializer_class = CandidateSerializer

    filter_backends = [
        filters.SearchFilter,
        DjangoFilterBackend,
    ]

    search_fields = [
        "candidate_name",
        "email",
        "applied_for",
    ]

    filterset_fields = ["status"]


class CandidateDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Candidate.objects.all()
    serializer_class = CandidateSerializer

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        candidate_name = instance.candidate_name

        self.perform_destroy(instance)

        return Response(
            {
                "message": "Candidate deleted successfully.",
                "candidate_name": candidate_name,
            },
            status=status.HTTP_200_OK,
        )
