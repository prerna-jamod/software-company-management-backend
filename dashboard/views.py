from datetime import date, timedelta

from django.utils import timezone
from django.db.models import Q

from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from rest_framework import status

from employees.models import (
    Employees,
    EmployeeAttendance,
    BreakLog,
    Holiday,
    EmployeeLeave,
)

from projects.models import Projects
from candidates.models import Candidate

from .models import ScheduleEvent
from .serializers import ScheduleEventSerializer


@api_view(["GET"])
def dashboard_summary(request):
    today = timezone.localdate()

    # Total employees
    total_employees = Employees.objects.count()

    # Total applicants
    total_applicants = Candidate.objects.count()

    # Total projects
    total_projects = Projects.objects.count()

    # Today's attendance records
    today_attendance = EmployeeAttendance.objects.filter(attendance_date=today)

    total_attendance = today_attendance.count()

    # Present employees: On Time or Late
    present_count = today_attendance.filter(status__in=["On Time", "Late"]).count()

    # Late employees
    late_count = today_attendance.filter(status="Late").count()

    # Attendance percentage
    attendance_percentage = (
        round((present_count / total_employees) * 100, 2) if total_employees else 0
    )

    current_date = today.strftime("%B %d, %Y")

    # Dashboard cards response
    summary_data = [
        {
            "icon": "React",
            "text": "Total Employee",
            "value": total_employees,
            "date": current_date,
        },
        {
            "icon": "React",
            "text": "Total Applicants",
            "value": total_applicants,
            "date": current_date,
        },
        {
            "icon": "React",
            "text": "Today Attendance",
            "value": present_count,
            "date": current_date,
        },
        {
            "icon": "React",
            "text": "Total Projects",
            "value": total_projects,
            "date": current_date,
        },
    ]

    return Response(summary_data)


@api_view(["GET"])
def attendance_overview(request):
    today = timezone.localdate()
    period = request.query_params.get("period", "week")

    if period != "week":
        return Response(
            {"error": "Currently only period=week is supported."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    week_start = today - timedelta(days=today.weekday())
    total_employees = Employees.objects.count()
    attendance_data = []

    for day_offset in range(7):
        current_date = week_start + timedelta(days=day_offset)

        records = EmployeeAttendance.objects.filter(attendance_date=current_date)

        on_time = records.filter(status="On Time").count()
        late = records.filter(status="Late").count()

        # Employees without an On Time or Late record
        absent = max(total_employees - on_time - late, 0)

        if total_employees:
            present_pct = round(on_time / total_employees * 100, 2)
            late_pct = round(late / total_employees * 100, 2)
            absent_pct = round(100 - present_pct - late_pct, 2)
        else:
            present_pct = late_pct = absent_pct = 0

        if current_date > today:
            day_status = "Upcoming"
        elif not records.exists():
            day_status = "No Data"
        else:
            day_status = "Recorded"

        attendance_data.append(
            {
                "date": str(current_date),
                "day": current_date.strftime("%a"),
                "total_employees": total_employees,
                "present": on_time,
                "late": late,
                "absent": absent,
                "present_percentage": present_pct,
                "late_percentage": late_pct,
                "absent_percentage": absent_pct,
                "attendance_status": day_status,
                "colors": {
                    "present": "#7C3AED",
                    "late": "#FACC15",
                    "absent": "#EF4444",
                },
            }
        )

    return Response(
        {
            "period": "week",
            "week_start": str(week_start),
            "week_end": str(week_start + timedelta(days=6)),
            "attendance_overview": attendance_data,
        }
    )


def get_employee_work_status(employee):
    attendance = (
        EmployeeAttendance.objects.filter(
            employee=employee, check_in_at__isnull=False, check_out_at__isnull=True
        )
        .order_by("-check_in_at")
        .first()
    )

    if not attendance:
        return {
            "status": "not_checked_in",
            "is_checked_in": False,
            "is_on_break": False,
            "working_seconds": 0,
            "working_hours": 0,
            "target_seconds": 28800,
            "eight_hours_completed": False,
            "active_break": None,
            "attendance": None,
        }

    now = timezone.now()
    elapsed_seconds = (now - attendance.check_in_at).total_seconds()

    completed_break_seconds = 0
    active_break = None

    for break_log in attendance.break_logs.all():
        if break_log.ended_at:
            completed_break_seconds += break_log.duration_seconds or int(
                (break_log.ended_at - break_log.started_at).total_seconds()
            )
        else:
            active_break = break_log

    active_break_seconds = 0

    if active_break:
        active_break_seconds = (now - active_break.started_at).total_seconds()

    working_seconds = max(
        0, int(elapsed_seconds - completed_break_seconds - active_break_seconds)
    )

    return {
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
                "expected_duration_minutes": active_break.expected_duration_minutes,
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


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def today_attendance(request):
    today = timezone.localdate()

    # Logged-in employee identify using JWT user's email
    user_email = getattr(request.user, "email", None)

    employee = (
        Employees.objects.filter(email__iexact=user_email).first()
        if user_email
        else None
    )

    if not employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    # Logged-in employee's work status
    work_status = get_employee_work_status(employee)

    # Today's attendance for all employees
    attendance_records = (
        EmployeeAttendance.objects.filter(attendance_date=today)
        .select_related("employee")
        .order_by("check_in", "id")
    )

    total_records = attendance_records.count()

    # Pagination
    paginator = PageNumberPagination()
    paginator.page_size = 10

    page_records = paginator.paginate_queryset(attendance_records, request)

    attendance_data = []

    for record in page_records:
        emp = record.employee

        attendance_data.append(
            {
                "attendance_id": record.id,
                "employee_id": emp.id,
                "employee_name": emp.name,
                "designation": emp.designation,
                "employee_type": emp.employee_type,
                "check_in": (
                    record.check_in.strftime("%I:%M %p") if record.check_in else None
                ),
                "status": record.status,
                "attendance_date": str(record.attendance_date),
            }
        )

    return Response(
        {
            "date": str(today),
            "work_status": work_status,
            "total_records": total_records,
            "attendance": attendance_data,
            "pagination": {
                "current_page": paginator.page.number,
                "total_pages": paginator.page.paginator.num_pages,
                "next": paginator.get_next_link(),
                "previous": paginator.get_previous_link(),
            },
        }
    )


@api_view(["GET"])
def calendar_events(request):
    start_date = request.query_params.get("start_date")
    end_date = request.query_params.get("end_date")

    holidays = Holiday.objects.all()
    leaves = EmployeeLeave.objects.select_related("employee").all()

    # Optional date-range filtering
    if start_date:
        holidays = holidays.filter(date__gte=start_date)
        leaves = leaves.filter(end_date__gte=start_date)

    if end_date:
        holidays = holidays.filter(date__lte=end_date)
        leaves = leaves.filter(start_date__lte=end_date)

    events = []

    for holiday in holidays:
        events.append(
            {
                "id": f"holiday-{holiday.id}",
                "type": "Holiday",
                "title": holiday.holiday_name,
                "date": str(holiday.date),
                "day": holiday.date.strftime("%A"),
            }
        )

    for leave in leaves:
        events.append(
            {
                "id": f"leave-{leave.id}",
                "type": "Leave",
                "title": f"{leave.employee.name} - Leave",
                "employee_id": leave.employee_id,
                "employee_name": leave.employee.name,
                "start_date": str(leave.start_date),
                "end_date": str(leave.end_date),
                "status": leave.status,
                "reason": leave.reason,
            }
        )

    events.sort(key=lambda event: event.get("date", event.get("start_date", "")))

    return Response(
        {
            "total_events": len(events),
            "events": events,
        }
    )


@api_view(["GET", "POST"])
def my_schedule(request):

    # POST: Create a schedule event
    if request.method == "POST":
        serializer = ScheduleEventSerializer(data=request.data)

        if serializer.is_valid():
            event = serializer.save()

            return Response(
                {
                    "message": "Schedule event created successfully.",
                    "event": ScheduleEventSerializer(event).data,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    # GET: Fetch schedule events
    events = ScheduleEvent.objects.all()

    selected_date = request.query_params.get("date")
    month = request.query_params.get("month")
    year = request.query_params.get("year")

    # Fetch events for one selected date
    if selected_date:
        try:
            parsed_date = date.fromisoformat(selected_date)
        except ValueError:
            return Response(
                {"error": "Use date format YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        events = events.filter(date=parsed_date)

    # Fetch events for a selected month and year
    elif month or year:
        if not month or not year:
            return Response(
                {"error": "Both month and year are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            month_number = int(month)
            year_number = int(year)

            if not 1 <= month_number <= 12:
                raise ValueError

            if not 1 <= year_number <= 9999:
                raise ValueError

        except ValueError:
            return Response(
                {"error": "Provide a valid month (1-12) and year."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        events = events.filter(
            date__year=year_number,
            date__month=month_number,
        )

    events = events.order_by("date", "start_time")
    data = ScheduleEventSerializer(events, many=True).data

    return Response(
        {
            "total_events": len(data),
            "events": data,
        },
        status=status.HTTP_200_OK,
    )
