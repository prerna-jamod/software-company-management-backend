from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

from .models import Job
from .serializers import JobSerializer

SAMPLE_JOBS = [
    {
        "sample_id": 1,
        "title": "React Developer",
        "department": "Engineering",
        "icon": "code-2",
        "location": "Indore",
        "type": "Full Time",
        "experience": "0–2 Years",
        "description": "Build modern, accessible and responsive user interfaces using React.",
        "skills": ["React", "JavaScript", "HTML", "CSS"],
        "responsibilities": [
            "Work on React development tasks and projects.",
            "Collaborate with team members to deliver quality solutions.",
            "Follow coding and frontend development best practices.",
            "Continuously learn and improve technical skills.",
        ],
        "requirements": [
            "Relevant knowledge of React, JavaScript, HTML and CSS.",
            "Good communication and problem-solving skills.",
            "Ability to work independently and within a team.",
        ],
        "visible": True,
        "is_sample": True,
        "approved_for_publication": False,
        "order": 1,
    },
    {
        "sample_id": 2,
        "title": "Python Developer",
        "department": "Engineering",
        "icon": "database",
        "location": "Indore",
        "type": "Full Time",
        "experience": "1–3 Years",
        "description": "Develop backend applications, APIs and reliable data-driven services.",
        "skills": ["Python", "Django", "REST API", "SQL"],
        "responsibilities": [
            "Work on Python backend tasks and projects.",
            "Develop and maintain APIs and backend services.",
            "Collaborate with team members to deliver reliable solutions.",
            "Continuously learn and improve technical skills.",
        ],
        "requirements": [
            "Relevant knowledge of Python, Django, REST API and SQL.",
            "Good communication and problem-solving skills.",
            "Ability to work independently and within a team.",
        ],
        "visible": True,
        "is_sample": True,
        "approved_for_publication": False,
        "order": 2,
    },
    {
        "sample_id": 3,
        "title": "UI/UX Designer",
        "department": "Design",
        "icon": "palette",
        "location": "Indore",
        "type": "Full Time",
        "experience": "0–2 Years",
        "description": "Create intuitive digital experiences, prototypes and thoughtful interfaces.",
        "skills": ["Figma", "Wireframing", "UI Design"],
        "responsibilities": [
            "Create user-focused designs and prototypes.",
            "Collaborate with developers and project teams.",
            "Follow UI/UX design best practices.",
            "Continuously improve design skills.",
        ],
        "requirements": [
            "Relevant knowledge of Figma, wireframing and UI design.",
            "Good communication and problem-solving skills.",
            "Ability to work independently and within a team.",
        ],
        "visible": True,
        "is_sample": True,
        "approved_for_publication": False,
        "order": 3,
    },
    {
        "sample_id": 4,
        "title": "QA Engineer",
        "department": "Quality",
        "icon": "flask-conical",
        "location": "Indore",
        "type": "Full Time",
        "experience": "0–2 Years",
        "description": "Improve software quality through testing and structured issue reporting.",
        "skills": ["Manual Testing", "Postman", "QA"],
        "responsibilities": [
            "Perform testing on applications and software.",
            "Report bugs and track issues.",
            "Collaborate with developers to improve quality.",
            "Follow software testing best practices.",
        ],
        "requirements": [
            "Relevant knowledge of manual testing, Postman and QA.",
            "Good communication and problem-solving skills.",
            "Ability to work independently and within a team.",
        ],
        "visible": True,
        "is_sample": True,
        "approved_for_publication": False,
        "order": 4,
    },
]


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

        db_jobs = list(JobSerializer(jobs, many=True).data)

        db_jobs = [
            job
            for job in db_jobs
            if any(
                [
                    job.get("description"),
                    job.get("skills"),
                    job.get("responsibilities"),
                    job.get("requirements"),
                ]
            )
        ]

        combined_jobs = []
        matched_sample_ids = []

        for db_job in db_jobs:

            sample = next(
                (
                    item
                    for item in SAMPLE_JOBS
                    if item["title"].lower() == db_job["title"].lower()
                    and item["department"].lower() == db_job["department"].lower()
                    and item["location"].lower() == db_job["location"].lower()
                ),
                None,
            )

            if sample:
                matched_sample_ids.append(sample["sample_id"])

                combined_jobs.append(
                    {
                        **sample,
                        "id": db_job["id"],
                        "salary": db_job["salary"],
                        "employment_type": db_job["employment_type"],
                        "work_mode": db_job["work_mode"],
                        "status": db_job["status"],
                        "created_at": db_job["created_at"],
                        "updated_at": db_job["updated_at"],
                        "is_sample": False,
                    }
                )

            else:
                combined_jobs.append(
                    {
                        "sample_id": None,
                        "id": db_job["id"],
                        "title": db_job["title"],
                        "department": db_job["department"],
                        "icon": None,
                        "location": db_job["location"],
                        "type": db_job["employment_type"],
                        "experience": None,
                        "description": None,
                        "skills": [],
                        "responsibilities": [],
                        "requirements": [],
                        "salary": db_job["salary"],
                        "employment_type": db_job["employment_type"],
                        "work_mode": db_job["work_mode"],
                        "status": db_job["status"],
                        "visible": True,
                        "is_sample": False,
                        "approved_for_publication": None,
                        "order": None,
                        "created_at": db_job["created_at"],
                        "updated_at": db_job["updated_at"],
                    }
                )

        # Add sample jobs which are not available in database
        for sample in SAMPLE_JOBS:

            if sample["sample_id"] not in matched_sample_ids:

                if department and sample["department"].lower() != department.lower():
                    continue

                if search and search.lower() not in sample["title"].lower():
                    continue

                combined_jobs.append(
                    {
                        **sample,
                        "id": None,
                        "salary": None,
                        "employment_type": sample["type"],
                        "work_mode": None,
                        "status": None,
                        "created_at": None,
                        "updated_at": None,
                    }
                )

        return Response({"jobs": combined_jobs})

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
