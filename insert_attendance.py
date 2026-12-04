from datetime import time, timedelta
from django.utils import timezone
from employees.models import Employees, EmployeeAttendance

today = timezone.localdate()
week_start = today - timedelta(days=today.weekday())

check_in_times = [
    time(9, 27),
    time(10, 15),
    time(10, 24),
    time(9, 10),
    time(9, 15),
    time(9, 29),
    time(9, 20),
    time(9, 29),
    time(10, 50),
    time(9, 29),
    time(9, 29),
    time(11, 30),
    time(9, 20),
    time(9, 35),
    time(9, 5),
    time(10, 5),
    time(9, 25),
    time(9, 40),
    time(9, 12),
    time(10, 20),
    time(9, 18),
    time(9, 32),
    time(9, 28),
    time(10, 10),
    time(9, 8),
    time(9, 45),
    time(9, 22),
    time(10, 30),
]

employees = list(Employees.objects.all().order_by("id"))

for day_offset in [0, 1]:  # Monday and Tuesday
    attendance_date = week_start + timedelta(days=day_offset)
    created_count = 0
    skipped_count = 0

    for index, emp in enumerate(employees):
        check_in = check_in_times[index % len(check_in_times)]
        status_value = "On Time" if check_in <= time(9, 30) else "Late"

        attendance, created = EmployeeAttendance.objects.get_or_create(
            employee=emp,
            attendance_date=attendance_date,
            defaults={
                "check_in": check_in,
                "status": status_value,
            },
        )

        if created:
            created_count += 1
        else:
            skipped_count += 1

    print("Date:", attendance_date)
    print("Created:", created_count)
    print("Skipped:", skipped_count)
    print(
        "Total:",
        EmployeeAttendance.objects.filter(attendance_date=attendance_date).count(),
    )
