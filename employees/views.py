import os
import json

from django.db import IntegrityError, transaction
from django.db.models import Count, Q

from django.utils import timezone
from datetime import datetime, time, timedelta
from django.utils.dateparse import parse_date
from django.shortcuts import get_object_or_404

from rest_framework import status
from .pagination import EmployeePagination
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response

from rest_framework.pagination import PageNumberPagination
from decimal import Decimal, InvalidOperation
import csv
from django.http import HttpResponse

from .models import Payroll
from .serializers import PayrollSerializer


from .models import (
    Employees,
    EmployeePersonalInfo,
    EmployeeProfessionalInfo,
    EmployeeDocument,
    EmployeeAccountAccess,
    EmployeeAttendance,
    BreakLog,
    EmployeeLeaveBalance,
    EmployeeLeave,
    LeaveComment,
    LeaveType,
    Holiday,
    Notification,
)

from .serializers import (
    EmployeeSerializer,
    EmployeeProfileImageField,
    EmployeePersonalInfoSerializer,
    EmployeeProfessionalInfoSerializer,
    EmployeeAccountAccessSerializer,
    EmployeeAttendanceSerializer,
    EmployeeLeaveSerializer,
    EmployeeLeaveBalanceSerializer,
)

# --------------------------------------------------
# FILE VALIDATION
# --------------------------------------------------

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".pdf"}
MAX_FILE_SIZE = 5 * 1024 * 1024

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
MAX_IMAGE_SIZE = 2 * 1024 * 1024


def validate_upload(uploaded_file, allowed_extensions, max_size):
    extension = os.path.splitext(uploaded_file.name)[1].lower()

    if extension not in allowed_extensions:
        return "Unsupported file extension."

    if uploaded_file.size == 0:
        return "Uploaded file is empty."

    if uploaded_file.size > max_size:
        return "File size exceeds the allowed limit."

    return None


# --------------------------------------------------
# PAGINATION
# --------------------------------------------------

def get_paginated_employees(request, employees):
    paginator = EmployeePagination()
    page = paginator.paginate_queryset(employees, request)

    serializer = EmployeeSerializer(
        page,
        many=True,
        context={"request": request},
    )

    return paginator.get_paginated_response(serializer.data)


# --------------------------------------------------
# CREATE EMPLOYEE / GET ALL EMPLOYEES
# --------------------------------------------------


@api_view(["GET", "POST"])
@parser_classes([MultiPartParser, FormParser])
def employee_list(request):

    if request.method == "GET":
        employees = Employees.objects.all().order_by("-id")
        return get_paginated_employees(request, employees)

    data = request.data
    profile_image = request.FILES.get("profile_image")

    # Profile image is mandatory when creating an employee
    if not profile_image:
        return Response(
            {"error": "Profile image is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    error = validate_upload(
        profile_image,
        ALLOWED_IMAGE_EXTENSIONS,
        MAX_IMAGE_SIZE,
    )

    if error:
        return Response(
            {"error": f"Profile image: {error}"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    first_name = data.get("first_name", "").strip()
    last_name = data.get("last_name", "").strip()
    name = data.get("name", "").strip()

    if not name:
        name = f"{first_name} {last_name}".strip()

    email = data.get("email", "").strip().lower()

    if not name or not email:
        return Response(
            {"error": "Employee name and email are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    common_data = {
        "name": name,
        "email": email,
        "employee_id": data.get("employee_id") or None,
        "employee_type": data.get("employee_type", "").strip(),
        "department": data.get("department", "").strip(),
        "designation": data.get("designation", "").strip(),
        "joining_date": data.get("joining_date") or None,
        "salary": data.get("salary") or 0,
        "status": data.get("status", "Permanent").strip(),
        "profile_image": profile_image,
    }

    personal_data = {
        "mobile_number": data.get("mobile_number", "").strip(),
        "date_of_birth": data.get("date_of_birth") or None,
        "marital_status": data.get("marital_status", "").strip(),
        "gender": data.get("gender", "").strip(),
        "nationality": data.get("nationality", "").strip(),
        "address": data.get("address", "").strip(),
        "city": data.get("city", "").strip(),
        "state": data.get("state", "").strip(),
        "zip_code": data.get("zip_code", "").strip(),
    }

    working_days_input = data.get("working_days", "[]")

    try:
        working_days = json.loads(working_days_input)

        if not isinstance(working_days, list):
            return Response(
                {"error": "working_days must be a JSON list."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    except (TypeError, json.JSONDecodeError):
        working_days = [
            day.strip() for day in working_days_input.split(",") if day.strip()
        ]

    professional_data = {
        "username": data.get("username") or None,
        "working_days": working_days,
        "office_location": data.get("office_location", "").strip(),
    }

    account_data = {
        "email": data.get("account_email", email).strip().lower(),
        "slack_id": data.get("slack_id", "").strip(),
        "skype_id": data.get("skype_id", "").strip(),
        "github_id": data.get("github_id", "").strip(),
    }

    document_fields = [
        ("appointment_letter", "appointment_letter"),
        ("salary_slips", "salary_slip"),
        ("relieving_letter", "relieving_letter"),
        ("experience_letter", "experience_letter"),
    ]

    files_to_save = []

    for form_key, document_type in document_fields:
        if form_key == "salary_slips":
            uploaded_files = request.FILES.getlist(form_key)
        else:
            uploaded_file = request.FILES.get(form_key)
            uploaded_files = [uploaded_file] if uploaded_file else []

        for uploaded_file in uploaded_files:
            error = validate_upload(
                uploaded_file,
                ALLOWED_EXTENSIONS,
                MAX_FILE_SIZE,
            )

            if error:
                return Response(
                    {"error": f"{uploaded_file.name}: {error}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            files_to_save.append((document_type, uploaded_file))

    try:
        with transaction.atomic():

            employee_serializer = EmployeeSerializer(data=common_data)
            employee_serializer.is_valid(raise_exception=True)
            employee = employee_serializer.save()

            personal_serializer = EmployeePersonalInfoSerializer(data=personal_data)
            personal_serializer.is_valid(raise_exception=True)

            EmployeePersonalInfo.objects.create(
                employee=employee,
                **personal_serializer.validated_data,
            )

            professional_serializer = EmployeeProfessionalInfoSerializer(
                data=professional_data
            )
            professional_serializer.is_valid(raise_exception=True)

            EmployeeProfessionalInfo.objects.create(
                employee=employee,
                **professional_serializer.validated_data,
            )

            account_serializer = EmployeeAccountAccessSerializer(data=account_data)
            account_serializer.is_valid(raise_exception=True)

            EmployeeAccountAccess.objects.create(
                employee=employee,
                **account_serializer.validated_data,
            )

            for document_type, uploaded_file in files_to_save:
                EmployeeDocument.objects.create(
                    employee=employee,
                    document_type=document_type,
                    file=uploaded_file,
                )

    except Exception:
        return Response(
            {
                "error": (
                    "Employee could not be created. "
                    "Check required fields, duplicate email/ID, "
                    "username and submitted data."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        EmployeeSerializer(
            employee,
            context={"request": request},
        ).data,
        status=status.HTTP_201_CREATED,
    )


# --------------------------------------------------
# FILTER EMPLOYEES
# --------------------------------------------------


@api_view(["GET"])
def employee_filter(request):
    employees = Employees.objects.all()

    department = request.query_params.get("department", "").strip()
    employee_type = request.query_params.get("type", "").strip()
    search = request.query_params.get("search", "").strip()

    if department:
        employees = employees.filter(department__iexact=department)

    if employee_type:
        normalized_type = employee_type.lower().replace("-", " ").strip()

        if normalized_type == "office":
            employees = employees.filter(employee_type__iexact="Office")

        elif normalized_type in ["work from home", "remote", "wfh"]:
            employees = employees.filter(
                Q(employee_type__iexact="Work from Home")
                | Q(employee_type__iexact="Remote")
                | Q(employee_type__iexact="WFH")
            )

        else:
            return Response(
                {"error": "Use type=Office or type=Work from Home."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    if search:
        employees = employees.filter(
            Q(name__icontains=search)
            | Q(employee_id__icontains=search)
            | Q(email__icontains=search)
        )

    response = get_paginated_employees(
        request,
        employees.order_by("-id"),
    )

    response.data["filters"] = {
        "department": department or None,
        "type": employee_type or None,
        "search": search or None,
    }

    return response


# --------------------------------------------------
# OFFICE EMPLOYEES
# --------------------------------------------------


@api_view(["GET"])
def office_employees(request):
    employees = Employees.objects.filter(employee_type__iexact="Office").order_by("-id")

    return get_paginated_employees(request, employees)


# --------------------------------------------------
# REMOTE EMPLOYEES
# --------------------------------------------------


@api_view(["GET"])
def remote_employees(request):
    employees = Employees.objects.filter(
        Q(employee_type__iexact="Work from Home")
        | Q(employee_type__iexact="Remote")
        | Q(employee_type__iexact="WFH")
    ).order_by("-id")

    return get_paginated_employees(request, employees)


# --------------------------------------------------
# GET / UPDATE / DELETE ONE EMPLOYEE
# --------------------------------------------------


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@parser_classes([MultiPartParser, FormParser])
def employee_detail(request, employee_id):

    employee = get_object_or_404(Employees, id=employee_id)

    if request.method == "GET":
        serializer = EmployeeSerializer(
            employee,
            context={"request": request},
        )
        return Response(serializer.data)

    if request.method in ["PUT", "PATCH"]:

        new_image = request.FILES.get("profile_image")

        if new_image:
            error = validate_upload(
                new_image,
                ALLOWED_IMAGE_EXTENSIONS,
                MAX_IMAGE_SIZE,
            )

            if error:
                return Response(
                    {"error": f"Profile image: {error}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        document_fields = [
            "appointment_letter",
            "salary_slips",
            "relieving_letter",
            "experience_letter",
        ]

        for field_name in document_fields:
            if field_name == "salary_slips":
                uploaded_files = request.FILES.getlist(field_name)
            else:
                uploaded_file = request.FILES.get(field_name)
                uploaded_files = [uploaded_file] if uploaded_file else []

            for uploaded_file in uploaded_files:
                error = validate_upload(
                    uploaded_file,
                    ALLOWED_EXTENSIONS,
                    MAX_FILE_SIZE,
                )

                if error:
                    return Response(
                        {"error": f"{uploaded_file.name}: {error}"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        serializer = EmployeeSerializer(
            employee,
            data=request.data,
            partial=(request.method == "PATCH"),
            context={"request": request},
        )

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    employee.delete()

    return Response(
        {"message": "Employee deleted successfully."},
        status=status.HTTP_200_OK,
    )


# --------------------------------------------------
# NEW: EMPLOYEE ATTENDANCE API
# GET: View records
# POST: Create a record
# --------------------------------------------------


@api_view(["GET", "POST"])
def employee_attendance(request, employee_id):

    employee = get_object_or_404(Employees, id=employee_id)

    if request.method == "GET":
        records = EmployeeAttendance.objects.filter(employee=employee).order_by(
            "-attendance_date"
        )

        serializer = EmployeeAttendanceSerializer(
            records,
            many=True,
        )

        return Response(
            {
                "employee": {
                    "id": employee.id,
                    "name": employee.name,
                    "email": employee.email,
                    "profile_image": EmployeeProfileImageField().to_representation(
                        employee.profile_image
                    ),
                },
                "count": records.count(),
                "attendance": serializer.data,
            }
        )

    serializer = EmployeeAttendanceSerializer(data=request.data)

    if serializer.is_valid():
        try:
            serializer.save(employee=employee)

        except Exception:
            return Response(
                {
                    "error": (
                        "Attendance could not be saved. "
                        "A record for this employee and date may "
                        "already exist."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "message": "Attendance saved successfully.",
                "attendance": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    return Response(
        serializer.errors,
        status=status.HTTP_400_BAD_REQUEST,
    )


# --------------------------------------------------
# LEAVE PERMISSION HELPER
# --------------------------------------------------


def get_current_employee(request):
    if not request.user.is_authenticated:
        return None

    user_email = getattr(request.user, "email", None)

    if not user_email:
        return None

    return Employees.objects.filter(email__iexact=user_email).first()


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def work_status(request):

    employee = get_current_employee(request)

    if not employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    # Find currently active attendance
    attendance = (
        EmployeeAttendance.objects.filter(
            employee=employee, check_in_at__isnull=False, check_out_at__isnull=True
        )
        .order_by("-check_in_at")
        .first()
    )

    if not attendance:
        return Response(
            {
                "status": "not_checked_in",
                "is_checked_in": False,
                "is_on_break": False,
                "working_seconds": 0,
                "working_hours": 0,
                "target_seconds": 28800,
                "eight_hours_completed": False,
                "attendance": None,
            }
        )

    now = timezone.now()

    # Calculate total elapsed time
    elapsed_seconds = int((now - attendance.check_in_at).total_seconds())

    completed_break_seconds = 0
    active_break = None

    break_logs = attendance.break_logs.all()

    for break_log in break_logs:

        if break_log.ended_at:
            completed_break_seconds += break_log.duration_seconds or int(
                (break_log.ended_at - break_log.started_at).total_seconds()
            )

        else:
            active_break = break_log

    active_break_seconds = 0

    if active_break:
        active_break_seconds = max(
            0, int((now - active_break.started_at).total_seconds())
        )

    working_seconds = max(
        0, elapsed_seconds - completed_break_seconds - active_break_seconds
    )

    return Response(
        {
            "status": "on_break" if active_break else "working",
            "is_checked_in": True,
            "is_on_break": bool(active_break),
            "working_seconds": working_seconds,
            "working_hours": round(working_seconds / 3600, 2),
            "target_seconds": 28800,
            "eight_hours_completed": working_seconds >= 28800,
            "active_break": (
                {
                    "id": active_break.id,
                    "reason": active_break.reason,
                    "started_at": active_break.started_at,
                    "expected_duration_minutes": (
                        active_break.expected_duration_minutes
                    ),
                }
                if active_break
                else None
            ),
            "attendance": {
                "id": attendance.id,
                "check_in_at": attendance.check_in_at,
                "attendance_date": attendance.attendance_date,
            },
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def clock_in(request):

    employee = get_current_employee(request)

    if not employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    latitude = request.data.get("latitude")
    longitude = request.data.get("longitude")
    address = request.data.get("address", "")

    # Location is mandatory
    if latitude is None or longitude is None:
        return Response(
            {"message": "GPS location is required for Clock In."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        latitude = Decimal(str(latitude))
        longitude = Decimal(str(longitude))

        if not latitude.is_finite() or not longitude.is_finite():
            raise InvalidOperation

        if not (-90 <= latitude <= 90):
            raise InvalidOperation

        if not (-180 <= longitude <= 180):
            raise InvalidOperation

    except (InvalidOperation, ValueError, TypeError):
        return Response(
            {"message": "Valid latitude and longitude are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    now = timezone.now()
    today = timezone.localdate()

    with transaction.atomic():

        # Prevent Clock In if an older shift is still active
        active_attendance = EmployeeAttendance.objects.filter(
            employee=employee, check_in_at__isnull=False, check_out_at__isnull=True
        ).first()

        if active_attendance:
            return Response(
                {
                    "message": "You already have an active work session.",
                    "attendance_id": active_attendance.id,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Only one Clock In record per day
        existing_attendance = EmployeeAttendance.objects.filter(
            employee=employee, attendance_date=today
        ).first()

        if existing_attendance:
            return Response(
                {
                    "message": "You have already used Clock In today.",
                    "attendance_id": existing_attendance.id,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            attendance = EmployeeAttendance.objects.create(
                employee=employee,
                attendance_date=today,
                check_in=timezone.localtime(now).time(),
                check_in_at=now,
                check_in_latitude=latitude,
                check_in_longitude=longitude,
                check_in_address=address,
                status="On Time",
            )

        except IntegrityError:
            return Response(
                {"message": "Attendance record already exists for today."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    return Response(
        {
            "message": "Clock In successful.",
            "status": "working",
            "attendance": {
                "id": attendance.id,
                "clock_in_at": attendance.check_in_at,
                "latitude": str(attendance.check_in_latitude),
                "longitude": str(attendance.check_in_longitude),
                "address": attendance.check_in_address,
            },
        },
        status=status.HTTP_201_CREATED,
    )


# --------------------------------------------------
# START BREAK / RESUME WORK API
# POST: action=start or action=end
# --------------------------------------------------


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def manage_break(request):

    employee = get_current_employee(request)

    if not employee:
        return Response(
            {"message": "Employee profile not found."}, status=status.HTTP_404_NOT_FOUND
        )

    action = request.data.get("action", "").strip().lower()
    now = timezone.now()

    if action not in ["start", "end"]:
        return Response(
            {"message": "Action must be start or end."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():

        attendance = (
            EmployeeAttendance.objects.select_for_update()
            .filter(
                employee=employee, check_in_at__isnull=False, check_out_at__isnull=True
            )
            .order_by("-check_in_at")
            .first()
        )

        if not attendance:
            return Response(
                {"message": "Please Clock In first."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        active_break = (
            BreakLog.objects.filter(attendance=attendance, ended_at__isnull=True)
            .order_by("-started_at")
            .first()
        )

        # START BREAK
        if action == "start":

            if active_break:
                return Response(
                    {"message": "You are already on a break."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            reason = request.data.get("reason", "").strip()

            allowed_reasons = dict(BreakLog.BREAK_CHOICES)

            if reason not in allowed_reasons:
                return Response(
                    {
                        "message": "Invalid break reason.",
                        "allowed_reasons": list(allowed_reasons.keys()),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            other_reason = request.data.get("other_reason", "").strip()

            if reason == "Other" and not other_reason:
                return Response(
                    {"message": "Please specify the other break reason."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            expected_duration = request.data.get("expected_duration_minutes")

            if expected_duration not in [None, ""]:
                try:
                    expected_duration = int(expected_duration)

                    if expected_duration <= 0:
                        raise ValueError

                except (ValueError, TypeError):
                    return Response(
                        {
                            "message": (
                                "Expected duration must be "
                                "a positive number of minutes."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            else:
                expected_duration = None

            break_log = BreakLog.objects.create(
                attendance=attendance,
                reason=reason,
                other_reason=other_reason,
                expected_duration_minutes=expected_duration,
                started_at=now,
            )

            return Response(
                {
                    "message": "Break started successfully.",
                    "status": "on_break",
                    "break": {
                        "id": break_log.id,
                        "reason": break_log.reason,
                        "other_reason": break_log.other_reason,
                        "started_at": break_log.started_at,
                        "expected_duration_minutes": (
                            break_log.expected_duration_minutes
                        ),
                    },
                },
                status=status.HTTP_201_CREATED,
            )

        # END BREAK / RESUME WORK
        if not active_break:
            return Response(
                {"message": "No active break found."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        duration_seconds = max(0, int((now - active_break.started_at).total_seconds()))

        active_break.ended_at = now
        active_break.duration_seconds = duration_seconds

        active_break.save(update_fields=["ended_at", "duration_seconds"])

        attendance.break_minutes = attendance.break_minutes + duration_seconds // 60

        attendance.save(update_fields=["break_minutes"])

        return Response(
            {
                "message": "Break ended. Work resumed successfully.",
                "status": "working",
                "break": {
                    "id": active_break.id,
                    "reason": active_break.reason,
                    "started_at": active_break.started_at,
                    "ended_at": active_break.ended_at,
                    "duration_seconds": duration_seconds,
                    "duration_minutes": round(duration_seconds / 60, 2),
                },
            },
            status=status.HTTP_200_OK,
        )


# --------------------------------------------------
# CLOCK OUT API
# POST: Complete attendance and calculate overtime
# --------------------------------------------------


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def clock_out(request):

    employee = get_current_employee(request)

    if not employee:
        return Response(
            {"message": "Employee profile not found."}, status=status.HTTP_404_NOT_FOUND
        )

    latitude = request.data.get("latitude")
    longitude = request.data.get("longitude")
    address = request.data.get("address", "")

    # GPS location is mandatory
    if latitude is None or longitude is None:
        return Response(
            {"message": "GPS location is required for Clock Out."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        latitude = Decimal(str(latitude))
        longitude = Decimal(str(longitude))

        if not latitude.is_finite() or not longitude.is_finite():
            raise InvalidOperation

        if not (-90 <= latitude <= 90):
            raise InvalidOperation

        if not (-180 <= longitude <= 180):
            raise InvalidOperation

    except (InvalidOperation, ValueError, TypeError):
        return Response(
            {"message": "Valid latitude and longitude are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    now = timezone.now()

    def format_duration(seconds):
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        remaining_seconds = seconds % 60

        return f"{hours:02d}:" f"{minutes:02d}:" f"{remaining_seconds:02d}"

    with transaction.atomic():

        # Find and lock active attendance
        attendance = (
            EmployeeAttendance.objects.select_for_update()
            .filter(
                employee=employee, check_in_at__isnull=False, check_out_at__isnull=True
            )
            .order_by("-check_in_at")
            .first()
        )

        if not attendance:
            return Response(
                {"message": "No active work session found. Please Clock In first."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Automatically end any active break
        break_logs = list(
            BreakLog.objects.select_for_update()
            .filter(attendance=attendance)
            .order_by("started_at")
        )

        for break_log in break_logs:

            if break_log.ended_at is None:

                duration_seconds = max(
                    0, int((now - break_log.started_at).total_seconds())
                )

                break_log.ended_at = now
                break_log.duration_seconds = duration_seconds

                break_log.save(update_fields=["ended_at", "duration_seconds"])

        # Calculate total break duration
        total_break_seconds = sum(
            (
                break_log.duration_seconds
                or int((break_log.ended_at - break_log.started_at).total_seconds())
            )
            for break_log in break_logs
        )

        # Calculate total session duration
        total_session_seconds = max(
            0, int((now - attendance.check_in_at).total_seconds())
        )

        # Actual working time = session - breaks
        actual_working_seconds = max(0, total_session_seconds - total_break_seconds)

        # Regular working time is maximum 8 hours
        regular_working_seconds = min(actual_working_seconds, 8 * 60 * 60)

        # Extra working time is overtime
        overtime_seconds = max(0, actual_working_seconds - (8 * 60 * 60))

        # Save final attendance record
        attendance.check_out_at = now
        attendance.check_out = timezone.localtime(now).time()

        attendance.check_out_latitude = latitude
        attendance.check_out_longitude = longitude
        attendance.check_out_address = str(address).strip()

        attendance.total_working_seconds = actual_working_seconds
        attendance.break_minutes = total_break_seconds // 60

        attendance.save(
            update_fields=[
                "check_out_at",
                "check_out",
                "check_out_latitude",
                "check_out_longitude",
                "check_out_address",
                "total_working_seconds",
                "break_minutes",
            ]
        )

    return Response(
        {
            "message": "Clock Out successful. Attendance completed.",
            "status": "completed",
            "attendance": {
                "id": attendance.id,
                "attendance_date": attendance.attendance_date,
                "clock_in_at": attendance.check_in_at,
                "clock_out_at": attendance.check_out_at,
                "total_session_seconds": total_session_seconds,
                "total_session_duration": format_duration(total_session_seconds),
                "total_break_seconds": total_break_seconds,
                "total_break_duration": format_duration(total_break_seconds),
                "actual_working_seconds": actual_working_seconds,
                "actual_working_duration": format_duration(actual_working_seconds),
                "regular_working_seconds": regular_working_seconds,
                "regular_working_duration": format_duration(regular_working_seconds),
                "overtime_seconds": overtime_seconds,
                "overtime_duration": format_duration(overtime_seconds),
                "working_hours": round(actual_working_seconds / 3600, 2),
                "overtime_hours": round(overtime_seconds / 3600, 2),
                "eight_hours_completed": (actual_working_seconds >= 28800),
                "location": {
                    "latitude": str(latitude),
                    "longitude": str(longitude),
                    "address": attendance.check_out_address,
                },
            },
        },
        status=status.HTTP_200_OK,
    )


def is_hr_or_admin(request):
    user = request.user

    if not user.is_authenticated:
        return False

    if user.is_staff or user.is_superuser:
        return True

    user_email = getattr(user, "email", None)

    if not user_email:
        return False

    return Employees.objects.filter(
        email__iexact=user_email, role__in=["HR", "Admin"]
    ).exists()


def get_leave_type_name(leave):
    leave_type = LeaveType.objects.filter(code=leave.leave_type).first()

    return leave_type.name if leave_type else leave.leave_type


# --------------------------------------------------
# GET ALL ACTIVE LEAVE TYPES
# --------------------------------------------------


@api_view(["GET"])
def leave_types(request):

    types = LeaveType.objects.filter(is_active=True).order_by("id")

    data = [
        {
            "code": item.code,
            "name": item.name,
            "annual_entitlement": float(item.annual_entitlement),
            "color": item.color,
        }
        for item in types
    ]

    return Response(
        {
            "count": len(data),
            "leave_types": data,
        }
    )


# --------------------------------------------------
# GET INDIVIDUAL EMPLOYEE LEAVE BALANCE
# --------------------------------------------------
# --------------------------------------------------
# GET INDIVIDUAL EMPLOYEE LEAVE BALANCE
# --------------------------------------------------


@api_view(["GET"])
def employee_leave_balance(request, employee_id):

    employee = get_object_or_404(Employees, id=employee_id)

    active_types = LeaveType.objects.filter(is_active=True).order_by("id")

    leave_data = []

    total_granted = Decimal("0.0")
    total_used = Decimal("0.0")

    with transaction.atomic():

        for leave_type in active_types:

            balance, created = EmployeeLeaveBalance.objects.get_or_create(
                employee=employee,
                leave_type=leave_type.code,
                defaults={
                    "allocated_days": leave_type.annual_entitlement,
                    "used_days": 0,
                },
            )

            granted = balance.allocated_days
            used = balance.used_days
            remaining = balance.remaining_days

            total_granted += granted
            total_used += used

            entitlement_value = format(
                leave_type.annual_entitlement.normalize(), "f"
            )

            leave_data.append({
                "code": leave_type.code,
                "name": leave_type.name,
                "balance": float(remaining),
                "granted": float(granted),
                "used": float(used),
                "entitlement": f"{entitlement_value}/year*",
                "color": leave_type.color,
            })

    total_remaining = total_granted - total_used

    return Response(
        {
            "employee_id": employee.id,
            "employee_name": employee.name,
            "leave_balances": leave_data,
            "total_granted": float(total_granted),
            "total_used": float(total_used),
            "total_remaining": float(total_remaining),
        },
        status=status.HTTP_200_OK,
    )

# --------------------------------------------------
# GET ALL EMPLOYEE LEAVE BALANCES
# HR / ADMIN ONLY
# --------------------------------------------------

# --------------------------------------------------
# GET ALL EMPLOYEE LEAVE BALANCES
# HR / ADMIN ONLY
# --------------------------------------------------


@api_view(["GET"])
def all_employee_leave_balances(request):

    if not is_hr_or_admin(request):
        return Response(
            {"error": "Only HR/Admin can view all employee leave balances."},
            status=status.HTTP_403_FORBIDDEN,
        )

    active_types = LeaveType.objects.filter(is_active=True)

    with transaction.atomic():

        employees = Employees.objects.all()

        for employee in employees:

            for leave_type in active_types:

                EmployeeLeaveBalance.objects.get_or_create(
                    employee=employee,
                    leave_type=leave_type.code,
                    defaults={
                        "allocated_days": leave_type.annual_entitlement,
                        "used_days": 0,
                    },
                )

    balances = EmployeeLeaveBalance.objects.select_related("employee").order_by(
        "employee__name", "leave_type"
    )

    serializer = EmployeeLeaveBalanceSerializer(balances, many=True)

    return Response(
        {
            "count": balances.count(),
            "balances": serializer.data,
        },
        status=status.HTTP_200_OK,
    )


# --------------------------------------------------
# CREATE / UPDATE EMPLOYEE LEAVE ALLOCATION
# HR / ADMIN ONLY
# --------------------------------------------------


@api_view(["POST", "PATCH"])
def manage_employee_leave_balance(request, employee_id):

    if not is_hr_or_admin(request):
        return Response(
            {"error": "Only HR/Admin can manage leave balances."},
            status=status.HTTP_403_FORBIDDEN,
        )

    employee = get_object_or_404(Employees, id=employee_id)

    balances_data = request.data.get("balances")

    if not isinstance(balances_data, list) or not balances_data:
        return Response(
            {"error": "Send a non-empty balances list."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Get active leave types dynamically from database.

    allowed_types = set(
        LeaveType.objects.filter(is_active=True).values_list("code", flat=True)
    )

    seen_types = set()
    validated_items = []

    # Validate all entries before updating anything.

    for item in balances_data:

        if not isinstance(item, dict):
            return Response(
                {"error": "Each balance entry must be an object."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        leave_type = item.get("leave_type")
        allocated_value = item.get("allocated_days")

        if leave_type not in allowed_types:
            return Response(
                {"error": f"Invalid or inactive leave type: {leave_type}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if leave_type in seen_types:
            return Response(
                {"error": f"Duplicate leave type: {leave_type}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        seen_types.add(leave_type)

        try:
            allocated_days = Decimal(str(allocated_value))
        except (InvalidOperation, TypeError, ValueError):
            return Response(
                {"error": f"Invalid allocated_days for {leave_type}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            not allocated_days.is_finite()
            or allocated_days < 0
            or allocated_days * 2 != (allocated_days * 2).to_integral_value()
        ):
            return Response(
                {
                    "error": (
                        "Allocation must be non-negative " "and in 0.5-day increments."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        validated_items.append((leave_type, allocated_days))

    # Update all balances atomically.

    with transaction.atomic():

        employee = Employees.objects.select_for_update().get(id=employee_id)

        existing_balances = {
            balance.leave_type: balance
            for balance in (
                EmployeeLeaveBalance.objects.select_for_update().filter(
                    employee=employee, leave_type__in=seen_types
                )
            )
        }

        # Validate existing used leaves.

        for leave_type, allocated_days in validated_items:

            balance = existing_balances.get(leave_type)

            if balance and allocated_days < balance.used_days:
                return Response(
                    {
                        "error": (
                            f"{leave_type} allocation cannot be less "
                            f"than already used leaves "
                            f"({balance.used_days})."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        updated_balances = []

        for leave_type, allocated_days in validated_items:

            balance = existing_balances.get(leave_type)

            if balance is None:

                balance = EmployeeLeaveBalance.objects.create(
                    employee=employee,
                    leave_type=leave_type,
                    allocated_days=allocated_days,
                    used_days=0,
                )

            else:

                balance.allocated_days = allocated_days

                balance.save(update_fields=["allocated_days", "updated_at"])

            updated_balances.append(balance)

    serializer = EmployeeLeaveBalanceSerializer(updated_balances, many=True)

    return Response(
        {
            "message": "Employee leave balances updated successfully.",
            "employee_id": employee.id,
            "employee_name": employee.name,
            "balances": serializer.data,
        },
        status=status.HTTP_200_OK,
    )


# --------------------------------------------------
# EMPLOYEE LEAVE LIST / CREATE
# GET: Employee leave history
# POST: Apply for leave
# --------------------------------------------------


@api_view(["GET", "POST"])
def employee_leave_list(request, employee_id):

    employee = get_object_or_404(Employees, id=employee_id)

    # GET: Employee leave history

    if request.method == "GET":

        leaves = EmployeeLeave.objects.filter(employee=employee).order_by(
            "-applied_date", "-id"
        )

        leave_status = request.query_params.get("status", "").strip()

        if leave_status:

            allowed_statuses = [
                "Pending",
                "Approved",
                "Rejected",
            ]

            if leave_status not in allowed_statuses:
                return Response(
                    {"error": "Use Pending, Approved, or Rejected."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            leaves = leaves.filter(status=leave_status)

        serializer = EmployeeLeaveSerializer(
            leaves, many=True, context={"employee": employee}
        )

        return Response(
            {
                "employee_id": employee.id,
                "employee_name": employee.name,
                "count": leaves.count(),
                "leaves": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    # POST: Apply for leave

    serializer = EmployeeLeaveSerializer(
        data=request.data, context={"employee": employee}
    )

    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():

        leave = serializer.save(employee=employee)

        recipients = Employees.objects.filter(
            role__in=["HR", "Team Leader", "Admin"]
        ).exclude(id=employee.id)

        notifications = [
            Notification(
                recipient=recipient,
                sender_name=employee.name,
                title="Leave Request",
                message=(
                    f"{employee.name} has applied for "
                    f"{get_leave_type_name(leave)} "
                    f"from {leave.start_date} to {leave.end_date}."
                ),
                category="Leaves",
            )
            for recipient in recipients
        ]

        if notifications:
            Notification.objects.bulk_create(notifications)

    return Response(
        {
            "message": "Leave request submitted successfully.",
            "leave": EmployeeLeaveSerializer(
                leave, context={"employee": employee}
            ).data,
            "notifications_created": len(notifications),
        },
        status=status.HTTP_201_CREATED,
    )


# --------------------------------------------------
# GET / APPROVE / REJECT / DELETE LEAVE
# HR / ADMIN ONLY FOR ACTIONS
# --------------------------------------------------



@api_view(["GET", "PATCH", "DELETE"])
def employee_leave_detail(request, leave_id):

    # GET: View leave details
    if request.method == "GET":

        leave = get_object_or_404(
            EmployeeLeave.objects.select_related(
                "employee", "approved_by"
            ),
            id=leave_id
        )

        leave_type = LeaveType.objects.filter(
            code=leave.leave_type
        ).first()

        holidays = Holiday.objects.filter(
            date__range=[leave.start_date, leave.end_date]
        ).order_by("date")

        balance = EmployeeLeaveBalance.objects.filter(
            employee=leave.employee,
            leave_type=leave.leave_type
        ).first()

        comments = leave.comments.select_related("employee").all()

        return Response(
            {
                "id": leave.id,

                "application_by": {
                    "id": leave.employee.id,
                    "name": leave.employee.name,
                    "designation": leave.employee.designation,
                    "profile_image": EmployeeProfileImageField().to_representation(
                        leave.employee.profile_image
                    ),
                },

                "reporting_manager": leave.reporting_manager,
                "application_date": leave.applied_date,

                "approved_by": (
                    leave.approved_by.name if leave.approved_by else None
                ),
                "approved_on": leave.approved_on,

                "status": leave.status,

                "application_details": {
                    "leave_type": {
                        "code": leave.leave_type,
                        "name": leave_type.name if leave_type else leave.leave_type,
                        "color": leave_type.color if leave_type else None,
                    },
                    "start_date": leave.start_date,
                    "end_date": leave.end_date,
                    "duration": leave.duration,
                    "duration_label": (
                        "Half Day" if leave.duration == "HALF" else "Full Day"
                    ),
                    "half_day_session": leave.half_day_session,
                    "total_days": float(leave.days),

                    "holidays": [
                        {
                            "name": holiday.holiday_name,
                            "date": holiday.date,
                            "day": holiday.day,
                        }
                        for holiday in holidays
                    ],
                    "holiday_count": holidays.count(),
                },

                "leave_balance": {
                    "granted": float(balance.allocated_days) if balance else 0,
                    "used": float(balance.used_days) if balance else 0,
                    "remaining": float(balance.remaining_days) if balance else 0,
                },

                "reason": leave.reason,

                "comments": [
                    {
                        "id": comment.id,
                        "employee_name": comment.employee.name,
                        "comment": comment.comment,
                        "created_at": comment.created_at,
                    }
                    for comment in comments
                ],
            },
            status=status.HTTP_200_OK
        )

    # Only HR/Admin can approve, reject or delete
    if not is_hr_or_admin(request):
        return Response(
            {
                "error": (
                    "Only HR/Admin can approve, reject or delete leave requests."
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    # PATCH: Approve or reject leave
    if request.method == "PATCH":

        new_status = request.data.get("status")

        if new_status not in ["Approved", "Rejected"]:
            return Response(
                {"error": "Status must be Approved or Rejected."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():

            leave = get_object_or_404(
                EmployeeLeave.objects.select_for_update(),
                id=leave_id
            )

            if leave.status != "Pending":
                return Response(
                    {
                        "error": (
                            "Only Pending leave requests "
                            "can be approved or rejected."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            employee = leave.employee

            # Deduct balance only when approved
            if new_status == "Approved":

                balance = (
                    EmployeeLeaveBalance.objects.select_for_update()
                    .filter(
                        employee=employee,
                        leave_type=leave.leave_type
                    )
                    .first()
                )

                if balance is None:
                    return Response(
                        {
                            "error": (
                                f"{get_leave_type_name(leave)} balance "
                                "has not been configured for this employee."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                if balance.remaining_days < leave.days:
                    return Response(
                        {
                            "error": "Insufficient leave balance.",
                            "leave_required": str(leave.days),
                            "remaining_balance": str(balance.remaining_days),
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                balance.used_days += leave.days

                balance.save(
                    update_fields=["used_days", "updated_at"]
                )

            leave.status = new_status

            if new_status == "Approved":
                leave.approved_by = get_current_employee(request)
                leave.approved_on = timezone.now()

            leave.save(
                update_fields=[
                    "status",
                    "approved_by",
                    "approved_on"
                ]
            )

            action = new_status.lower()

            Notification.objects.create(
                recipient=employee,
                sender_name="HR Team",
                title=f"Leave {new_status}",
                message=(
                    f"Your {get_leave_type_name(leave)} "
                    f"request from {leave.start_date} to "
                    f"{leave.end_date} has been {action}."
                ),
                category="Leaves",
            )

        return Response(
            {
                "message": f"Leave request {action} successfully.",
                "leave": EmployeeLeaveSerializer(
                    leave,
                    context={"employee": employee}
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    # DELETE: Restore balance if leave was approved
    with transaction.atomic():

        leave = get_object_or_404(
            EmployeeLeave.objects.select_for_update(),
            id=leave_id
        )

        if leave.status == "Approved":

            balance = (
                EmployeeLeaveBalance.objects.select_for_update()
                .filter(
                    employee=leave.employee,
                    leave_type=leave.leave_type
                )
                .first()
            )

            if balance is None or balance.used_days < leave.days:
                return Response(
                    {"error": "Leave balance could not be safely restored."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            balance.used_days -= leave.days

            balance.save(
                update_fields=["used_days", "updated_at"]
            )

        leave.delete()

    return Response(
        {"message": "Leave request deleted successfully."},
        status=status.HTTP_200_OK
    )


# --------------------------------------------------
# EMPLOYEE LEAVE LEDGER API
# GET: View employee leave transactions and current balance
# --------------------------------------------------

@api_view(["GET"])
def employee_leave_ledger(request, employee_id):

    employee = get_object_or_404(Employees, id=employee_id)

    # Get all leave records of employee
    leaves = (
        EmployeeLeave.objects
        .filter(employee=employee)
        .select_related("employee", "approved_by")
        .order_by("-applied_date", "-id")
    )

    # Optional status filter
    leave_status = request.query_params.get("status", "").strip()

    if leave_status:
        allowed_statuses = ["Pending", "Approved", "Rejected"]

        if leave_status not in allowed_statuses:
            return Response(
                {"error": "Use Pending, Approved, or Rejected."},
                status=status.HTTP_400_BAD_REQUEST
            )

        leaves = leaves.filter(status=leave_status)

    # Get current balances without creating new records
    balances = (
        EmployeeLeaveBalance.objects
        .filter(employee=employee)
        .select_related("employee")
    )

    balance_map = {
        balance.leave_type: balance
        for balance in balances
    }

    # Get leave type names dynamically
    leave_types = {
        item.code: item
        for item in LeaveType.objects.all()
    }

    ledger_data = []

    for leave in leaves:

        leave_type = leave_types.get(leave.leave_type)
        balance = balance_map.get(leave.leave_type)

        # Transaction date
        if leave.status == "Approved" and leave.approved_on:
            transaction_date = leave.approved_on.date()
        else:
            transaction_date = leave.applied_date

        # Transaction by
        if leave.approved_by:
            transaction_by = leave.approved_by.name
        elif leave.status == "Pending":
            transaction_by = leave.employee.name
        else:
            # Rejected actor is not stored in the existing model
            transaction_by = None

        ledger_data.append({
            "id": leave.id,

            "date": transaction_date,

            "leave_period": {
                "start_date": leave.start_date,
                "end_date": leave.end_date,
            },

            "leave_detail": {
                "leave_type": leave.leave_type,
                "leave_type_name": (
                    leave_type.name if leave_type else leave.leave_type
                ),
                "duration": (
                    "Half Day" if leave.duration == "HALF"
                    else "Full Day"
                ),
                "half_day_session": leave.half_day_session,
            },

            "transaction": leave.status,

            "transaction_by": transaction_by,

            "days": float(leave.days),

            # This is the current balance, not historical balance
            "balance": (
                float(balance.remaining_days) if balance else None
            ),
        })

    # Current leave balance summary
    balance_data = []

    for balance in balances:

        leave_type = leave_types.get(balance.leave_type)

        balance_data.append({
            "leave_type": balance.leave_type,
            "leave_type_name": (
                leave_type.name if leave_type else balance.leave_type
            ),
            "allocated_days": float(balance.allocated_days),
            "used_days": float(balance.used_days),
            "remaining_days": float(balance.remaining_days),
        })

    return Response(
        {
            "employee": {
                "id": employee.id,
                "name": employee.name,
                "email": employee.email,
            },

            "count": len(ledger_data),

            "leave_balances": balance_data,

            "ledger": ledger_data,
        },
        status=status.HTTP_200_OK
    )


# --------------------------------------------------
# HOLIDAY LIST / ADD NEW HOLIDAY API
# GET: List, search, upcoming and past holidays
# POST: Add a new holiday
# --------------------------------------------------


@api_view(["GET", "POST"])
def holiday_list(request):

    # GET: Retrieve holidays
    if request.method == "GET":
        holidays = Holiday.objects.all().order_by("date")

        # Search by holiday name
        search = request.query_params.get("search", "").strip()

        if search:
            holidays = holidays.filter(holiday_name__icontains=search)

        # Filter: all, upcoming or past
        holiday_type = request.query_params.get("type", "all").strip().lower()

        today = timezone.localdate()

        if holiday_type == "upcoming":
            holidays = holidays.filter(date__gte=today)

        elif holiday_type == "past":
            holidays = holidays.filter(date__lt=today)

        elif holiday_type != "all":
            return Response(
                {"error": ("Invalid type. Use all, upcoming, or past.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        holiday_data = [
            {
                "id": holiday.id,
                "holiday_name": holiday.holiday_name,
                "date": holiday.date.isoformat(),
                "day": holiday.day,
            }
            for holiday in holidays
        ]

        return Response(
            {
                "count": len(holiday_data),
                "type": holiday_type,
                "search": search or None,
                "holidays": holiday_data,
            },
            status=status.HTTP_200_OK,
        )

    # POST: Create a new holiday
    holiday_name = request.data.get("holiday_name", "").strip()

    date_input = request.data.get("date", "").strip()

    if not holiday_name:
        return Response(
            {"error": "Holiday name is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not date_input:
        return Response(
            {"error": "Holiday date is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    holiday_date = parse_date(date_input)

    if holiday_date is None:
        return Response(
            {"error": ("Invalid date format. Use YYYY-MM-DD.")},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if Holiday.objects.filter(date=holiday_date).exists():
        return Response(
            {"error": ("A holiday already exists for this date.")},
            status=status.HTTP_400_BAD_REQUEST,
        )

    holiday = Holiday.objects.create(
        holiday_name=holiday_name,
        date=holiday_date,
    )

    return Response(
        {
            "message": "Holiday added successfully.",
            "holiday": {
                "id": holiday.id,
                "holiday_name": holiday.holiday_name,
                "date": holiday.date.isoformat(),
                "day": holiday.day,
            },
        },
        status=status.HTTP_201_CREATED,
    )

# --------------------------------------------------
# DELETE HOLIDAY API
# DELETE: Remove a holiday by ID
# --------------------------------------------------

@api_view(["DELETE"])
def holiday_detail(request, holiday_id):

    holiday = get_object_or_404(Holiday, id=holiday_id)

    holiday_name = holiday.holiday_name

    holiday.delete()

    return Response(
        {
            "message": "Holiday deleted successfully.",
            "holiday_id": holiday_id,
            "holiday_name": holiday_name,
        },
        status=status.HTTP_200_OK,
    )

# --------------------------------------------------
# NOTIFICATION LIST / CREATE API
# GET: List, search, filter, pagination
# POST: Create notification
# --------------------------------------------------


class NotificationPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


def notification_to_dict(notification):
    return {
        "id": notification.id,
        "recipient": notification.recipient_id,
        "sender_name": notification.sender_name,
        "title": notification.title,
        "message": notification.message,
        "category": notification.category,
        "is_read": notification.is_read,
        "created_at": notification.created_at.isoformat(),
    }


@api_view(["GET", "POST"])
def notification_list(request):

    # GET: List notifications
    if request.method == "GET":
        notifications = Notification.objects.select_related("recipient").all()

        # Optional employee-specific notifications
        recipient_id = request.query_params.get("recipient_id", "").strip()

        if recipient_id:
            if not recipient_id.isdigit():
                return Response(
                    {"error": "recipient_id must be a valid integer."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            notifications = notifications.filter(recipient_id=int(recipient_id))

        # Search title, message, sender or category
        search = request.query_params.get("search", "").strip()

        if search:
            notifications = notifications.filter(
                Q(title__icontains=search)
                | Q(message__icontains=search)
                | Q(sender_name__icontains=search)
                | Q(category__icontains=search)
            )

        # Filter by category
        category = request.query_params.get("category", "").strip()

        if category:
            valid_categories = dict(Notification.CATEGORY_CHOICES)

            matched_category = next(
                (key for key in valid_categories if key.lower() == category.lower()),
                None,
            )

            if not matched_category:
                return Response(
                    {
                        "error": "Invalid category.",
                        "allowed_categories": list(valid_categories.keys()),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            notifications = notifications.filter(category=matched_category)

        # Filter unread / read notifications
        unread = request.query_params.get("unread", "").lower()

        if unread in ["true", "1", "yes"]:
            notifications = notifications.filter(is_read=False)

        elif unread in ["false", "0", "no"]:
            notifications = notifications.filter(is_read=True)

        elif unread:
            return Response(
                {"error": "Use unread=true or unread=false."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Paginate results
        paginator = NotificationPagination()
        page = paginator.paginate_queryset(
            notifications.order_by("-created_at", "-id"),
            request,
        )

        data = [notification_to_dict(item) for item in page]

        response = paginator.get_paginated_response(data)

        response.data["unread_count"] = notifications.filter(is_read=False).count()

        response.data["filters"] = {
            "recipient_id": recipient_id or None,
            "search": search or None,
            "category": category or None,
            "unread": unread or None,
        }

        return response

    # POST: Create a notification
    data = request.data

    title = data.get("title", "").strip()
    message = data.get("message", "").strip()
    sender_name = data.get("sender_name", "").strip()
    category = data.get("category", "General").strip()

    if not title or not message:
        return Response(
            {"error": "Title and message are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    valid_categories = dict(Notification.CATEGORY_CHOICES)

    matched_category = next(
        (key for key in valid_categories if key.lower() == category.lower()),
        None,
    )

    if not matched_category:
        return Response(
            {
                "error": "Invalid category.",
                "allowed_categories": list(valid_categories.keys()),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    recipient = None
    recipient_id = data.get("recipient_id")

    if recipient_id not in [None, ""]:
        if not str(recipient_id).isdigit():
            return Response(
                {"error": "recipient_id must be a valid integer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        recipient = get_object_or_404(
            Employees,
            id=int(recipient_id),
        )

    notification = Notification.objects.create(
        recipient=recipient,
        sender_name=sender_name,
        title=title,
        message=message,
        category=matched_category,
    )

    return Response(
        {
            "message": "Notification created successfully.",
            "notification": notification_to_dict(notification),
        },
        status=status.HTTP_201_CREATED,
    )


# --------------------------------------------------
# GET / MARK ONE NOTIFICATION AS READ
# --------------------------------------------------


@api_view(["GET", "PATCH"])
def notification_detail(request, notification_id):

    notification = get_object_or_404(
        Notification,
        id=notification_id,
    )

    if request.method == "GET":
        return Response(
            notification_to_dict(notification),
            status=status.HTTP_200_OK,
        )

    notification.is_read = True
    notification.save(update_fields=["is_read"])

    return Response(
        {
            "message": "Notification marked as read.",
            "notification": notification_to_dict(notification),
        },
        status=status.HTTP_200_OK,
    )


# --------------------------------------------------
# ALL DEPARTMENTS API
# GET: Departments, member count and employee preview
# --------------------------------------------------


@api_view(["GET"])
def all_departments(request):
    search = request.query_params.get("search", "").strip()

    department_groups = (
        Employees.objects.exclude(department__isnull=True)
        .exclude(department__exact="")
        .values("department")
        .annotate(members_count=Count("id"))
        .order_by("department")
    )

    result = []

    for item in department_groups:
        department_name = item["department"]

        employees = Employees.objects.filter(
            department__iexact=department_name
        ).order_by("name")

        if search and search.lower() not in department_name.lower():
            employees = employees.filter(name__icontains=search)

        employee_data = [
            {
                "id": employee.id,
                "name": employee.name,
                "designation": employee.designation,
                "profile_image": EmployeeProfileImageField().to_representation(
                    employee.profile_image
                ),
            }
            for employee in employees[:4]
        ]

        if search and not employee_data:
            continue

        result.append(
            {
                "department": department_name,
                "members_count": item["members_count"],
                "employees": employee_data,
                "view_all_url": (
                    "/api/employees/departments/"
                    f"{department_name}/employees/"
                ),
            }
        )

    return Response(
        {
            "total_departments": len(result),
            "departments": result,
        }
    )

# --------------------------------------------------
# VIEW ALL EMPLOYEES IN ONE DEPARTMENT
# --------------------------------------------------


@api_view(["GET"])
def department_employees(request, department_name):
    employees = Employees.objects.filter(
        department__iexact=department_name
    ).order_by("name")

    data = [
        {
            "id": employee.id,
            "name": employee.name,
            "designation": employee.designation,
            "department": employee.department,
            "profile_image": EmployeeProfileImageField().to_representation(
                employee.profile_image
            ),
        }
        for employee in employees
    ]

    if not data:
        return Response(
            {"message": "Department not found or has no employees."},
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response(
        {
            "department": department_name,
            "members_count": len(data),
            "employees": data,
        }
    )


@api_view(["GET", "POST"])
def payroll_list(request):
    if request.method == "GET":
        payrolls = Payroll.objects.select_related("employee").all()

        search = request.query_params.get("search", "").strip()
        department = request.query_params.get("department", "").strip()
        payroll_status = request.query_params.get("status", "").strip()

        if search:
            payrolls = payrolls.filter(employee__name__icontains=search)

        if department:
            payrolls = payrolls.filter(employee__department__iexact=department)

        if payroll_status:
            payrolls = payrolls.filter(status__iexact=payroll_status)

        payrolls = payrolls.order_by("id")

        paginator = PageNumberPagination()
        paginator.page_size = 10
        page = paginator.paginate_queryset(payrolls, request)

        serializer = PayrollSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    serializer = PayrollSerializer(data=request.data)

    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def payroll_detail(request, pk):
    try:
        payroll = Payroll.objects.select_related("employee").get(pk=pk)
    except Payroll.DoesNotExist:
        return Response(
            {"error": "Payroll record not found"}, status=status.HTTP_404_NOT_FOUND
        )

    if request.method == "GET":
        return Response(PayrollSerializer(payroll).data)

    if request.method in ["PUT", "PATCH"]:
        serializer = PayrollSerializer(
            payroll, data=request.data, partial=(request.method == "PATCH")
        )

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    payroll.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET"])
def payroll_export(request):
    payrolls = Payroll.objects.select_related("employee").all()

    search = request.query_params.get("search", "").strip()
    department = request.query_params.get("department", "").strip()
    payroll_status = request.query_params.get("status", "").strip()

    if search:
        payrolls = payrolls.filter(employee__name__icontains=search)

    if department:
        payrolls = payrolls.filter(employee__department__iexact=department)

    if payroll_status:
        payrolls = payrolls.filter(status__iexact=payroll_status)

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="payroll.csv"'

    writer = csv.writer(response)
    writer.writerow(
        [
            "Employee Name",
            "Department",
            "CTC",
            "Salary Per Month",
            "Deduction",
            "Status",
        ]
    )

    for payroll in payrolls.order_by("id"):
        writer.writerow(
            [
                payroll.employee.name,
                payroll.employee.department,
                payroll.ctc,
                payroll.salary_per_month,
                payroll.deduction,
                payroll.status,
            ]
        )

    return response

@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def leave_comments(request, leave_id):

    leave = get_object_or_404(EmployeeLeave, id=leave_id)

    if request.method == "GET":

        comments = leave.comments.select_related("employee").all()

        return Response([
            {
                "id": item.id,
                "employee_name": item.employee.name,
                "comment": item.comment,
                "created_at": item.created_at,
            }
            for item in comments
        ])

    employee = get_current_employee(request)

    if not employee:
        return Response(
            {"error": "Employee profile not found."},
            status=status.HTTP_404_NOT_FOUND
        )

    comment_text = request.data.get("comment", "").strip()

    if not comment_text:
        return Response(
            {"error": "Comment is required."},
            status=status.HTTP_400_BAD_REQUEST
        )

    comment = LeaveComment.objects.create(
        leave=leave,
        employee=employee,
        comment=comment_text
    )

    return Response(
        {
            "message": "Comment added successfully.",
            "comment": {
                "id": comment.id,
                "employee_name": employee.name,
                "comment": comment.comment,
                "created_at": comment.created_at,
            }
        },
        status=status.HTTP_201_CREATED
    )