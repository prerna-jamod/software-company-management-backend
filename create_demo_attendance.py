from datetime import date, time
from employees.models import Employees, EmployeeAttendance

employees = list(Employees.objects.order_by("id"))

if len(employees) != 29:
    raise ValueError(f"Expected 29 employees, found {len(employees)}")

daily_distribution = {
    date(2026, 11, 2): (20, 5, 4),
    date(2026, 11, 3): (18, 6, 5),
    date(2026, 11, 4): (22, 3, 4),
    date(2026, 11, 5): (19, 4, 6),
    date(2026, 11, 6): (21, 5, 3),
    date(2026, 11, 7): (15, 4, 10),
    date(2026, 11, 8): (0, 0, 29),
}

created_count = 0
skipped_count = 0

for attendance_date, counts in daily_distribution.items():
    on_time_count, late_count, absent_count = counts

    if sum(counts) != len(employees):
        raise ValueError(f"Invalid distribution: {attendance_date}")

    offset = (attendance_date - date(2026, 11, 2)).days
    rotated = employees[offset:] + employees[:offset]

    for index, employee in enumerate(rotated):
        if index < on_time_count:
            attendance_status = "On Time"
            check_in = time(9, 0)
            check_out = time(18, 0)
        elif index < on_time_count + late_count:
            attendance_status = "Late"
            check_in = time(10, 0)
            check_out = time(18, 0)
        else:
            attendance_status = "Absent"
            check_in = None
            check_out = None

        record, created = EmployeeAttendance.objects.get_or_create(
            employee=employee,
            attendance_date=attendance_date,
            defaults={
                "status": attendance_status,
                "check_in": check_in,
                "check_out": check_out,
                "break_minutes": 60,
            },
        )

        if created:
            created_count += 1
        else:
            skipped_count += 1

print("Created:", created_count)
print("Skipped:", skipped_count)
print(
    "Total:",
    EmployeeAttendance.objects.filter(
        attendance_date__range=(date(2026, 11, 2), date(2026, 11, 8))
    ).count(),
)
