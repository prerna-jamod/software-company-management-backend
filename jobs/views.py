from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

from .models import Job
from .serializers import JobSerializer


@api_view(["GET", "POST"])
def job_list_create(request):

    if request.method == "GET":
        jobs = Job.objects.all()

        job_status = request.query_params.get("status")
        department = request.query_params.get("department")
        search = request.query_params.get("search")

        if job_status:
            jobs = jobs.filter(status__iexact=job_status)

        if department:
            jobs = jobs.filter(department__iexact=department)

        if search:
            jobs = jobs.filter(title__icontains=search)

        serializer = JobSerializer(jobs, many=True)
        return Response(serializer.data)

    serializer = JobSerializer(data=request.data)

    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def job_detail(request, pk):

    try:
        job = Job.objects.get(pk=pk)
    except Job.DoesNotExist:
        return Response({"error": "Job not found"}, status=status.HTTP_404_NOT_FOUND)

    if request.method == "GET":
        serializer = JobSerializer(job)
        return Response(serializer.data)

    elif request.method in ["PUT", "PATCH"]:
        serializer = JobSerializer(
            job, data=request.data, partial=(request.method == "PATCH")
        )

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    elif request.method == "DELETE":
        job.delete()
        return Response(
            {"message": "Job deleted successfully"}, status=status.HTTP_200_OK
        )
