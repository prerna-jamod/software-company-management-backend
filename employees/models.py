from django.db import models
from django.db.models import Q
from django.core.exceptions import ValidationError
from decimal import Decimal
from datetime import timedelta


# 1. Common Employee Table
class Employees(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    designation = models.CharField(max_length=100)
    department = models.CharField(max_length=100)

    salary = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    joining_date = models.DateField(null=True, blank=True)

    employee_id = models.CharField(max_length=30, unique=True, null=True, blank=True)
    employee_type = models.CharField(max_length=30, blank=True)

    ROLE_CHOICES = [
        ("Employee", "Employee"),
        ("HR", "HR"),
        ("Team Leader", "Team Leader"),
        ("Admin", "Admin"),
        ("Manager", "Manager"),
    ]

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="Employee")

    status = models.CharField(max_length=30, default="Permanent")

    profile_image = models.ImageField(
        upload_to="profile_images/", null=True, blank=True
    )

    def __str__(self):
        return self.name


# 2. Personal Information Table
class EmployeePersonalInfo(models.Model):
    employee = models.OneToOneField(
        Employees, on_delete=models.CASCADE, related_name="personal_info"
    )

    mobile_number = models.CharField(max_length=15, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    marital_status = models.CharField(max_length=30, blank=True)
    gender = models.CharField(max_length=30, blank=True)
    nationality = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    zip_code = models.CharField(max_length=10, blank=True)

    def __str__(self):
        return f"Personal Info - {self.employee.name}"


# 3. Professional Information Table
class EmployeeProfessionalInfo(models.Model):
    employee = models.OneToOneField(
        Employees, on_delete=models.CASCADE, related_name="professional_info"
    )

    username = models.CharField(max_length=100, unique=True, null=True, blank=True)
    working_days = models.JSONField(default=list, blank=True)
    office_location = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f"Professional Info - {self.employee.name}"


# 4. Employee Documents Table
class EmployeeDocument(models.Model):
    DOCUMENT_CHOICES = [
        ("appointment_letter", "Appointment Letter"),
        ("salary_slip", "Salary Slip"),
        ("relieving_letter", "Relieving Letter"),
        ("experience_letter", "Experience Letter"),
    ]

    employee = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="documents"
    )

    document_type = models.CharField(max_length=30, choices=DOCUMENT_CHOICES)

    file = models.FileField(upload_to="employee_documents/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.employee.name} - {self.document_type}"


# 5. Account Access Table
class EmployeeAccountAccess(models.Model):
    employee = models.OneToOneField(
        Employees, on_delete=models.CASCADE, related_name="account_access"
    )

    email = models.EmailField(blank=True)
    slack_id = models.CharField(max_length=150, blank=True)
    skype_id = models.CharField(max_length=150, blank=True)
    github_id = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f"Account Access - {self.employee.name}"


# 6. NEW: Employee Attendance Table
class EmployeeAttendance(models.Model):

    ATTENDANCE_STATUS = [
        ("On Time", "On Time"),
        ("Late", "Late"),
        ("Absent", "Absent"),
        ("Leave", "Leave"),
    ]

    employee = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="attendance_records"
    )

    attendance_date = models.DateField()

    check_in = models.TimeField(null=True, blank=True)

    check_out = models.TimeField(null=True, blank=True)

    # Break duration in minutes
    break_minutes = models.PositiveIntegerField(default=0)

    status = models.CharField(
        max_length=20, choices=ATTENDANCE_STATUS, default="On Time"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    check_in_at = models.DateTimeField(null=True, blank=True)
    check_out_at = models.DateTimeField(null=True, blank=True)

    check_in_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    check_in_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )

    check_in_address = models.TextField(blank=True, default="")

    check_out_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    check_out_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )

    check_out_address = models.TextField(blank=True, default="")
    total_working_seconds = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-attendance_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "attendance_date"],
                name="unique_employee_attendance_per_day",
            )
        ]

    def __str__(self):
        return f"{self.employee.name} - " f"{self.attendance_date} - {self.status}"


class BreakLog(models.Model):

    BREAK_CHOICES = [
        ("Lunch", "Lunch"),
        ("Tea / Coffee", "Tea / Coffee"),
        ("Personal Work", "Personal Work"),
        ("Meeting", "Meeting"),
        ("Other", "Other"),
    ]

    attendance = models.ForeignKey(
        EmployeeAttendance, on_delete=models.CASCADE, related_name="break_logs"
    )

    reason = models.CharField(max_length=30, choices=BREAK_CHOICES)

    other_reason = models.TextField(blank=True, default="")

    expected_duration_minutes = models.PositiveIntegerField(null=True, blank=True)

    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)

    duration_seconds = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["started_at"]

    def __str__(self):
        return f"{self.attendance.employee.name} - {self.reason}"


# --------------------------------------------------
# LEAVE TYPE MASTER TABLE
# --------------------------------------------------


class LeaveType(models.Model):

    code = models.CharField(max_length=10, unique=True)

    name = models.CharField(max_length=100)

    annual_entitlement = models.DecimalField(max_digits=6, decimal_places=1, default=0)

    color = models.CharField(max_length=20, default="#607D8B")

    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        self.name = self.name.strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} - {self.name}"


# --------------------------------------------------
# EMPLOYEE LEAVE TABLE
# --------------------------------------------------

class EmployeeLeave(models.Model):

    DURATION_CHOICES = [
        ("FULL", "Full Day"),
        ("HALF", "Half Day"),
    ]

    HALF_DAY_CHOICES = [
        ("FIRST", "First Half"),
        ("SECOND", "Second Half"),
    ]

    STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Approved", "Approved"),
        ("Rejected", "Rejected"),
    ]

    employee = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        related_name="leaves"
    )

    leave_type = models.CharField(max_length=10, db_index=True)

    applied_date = models.DateField(auto_now_add=True)

    start_date = models.DateField()

    end_date = models.DateField()

    duration = models.CharField(
        max_length=10,
        choices=DURATION_CHOICES,
        default="FULL"
    )

    half_day_session = models.CharField(
        max_length=10,
        choices=HALF_DAY_CHOICES,
        null=True,
        blank=True
    )

    days = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        default=Decimal("1.0")
    )

    reporting_manager = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="Pending",
        db_index=True
    )

    approved_by = models.ForeignKey(
        Employees,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_leaves"
    )

    approved_on = models.DateTimeField(null=True, blank=True)

    reason = models.TextField(blank=True, default="")

    def clean(self):

        super().clean()

        if not self.start_date or not self.end_date:
            return

        if self.start_date > self.end_date:
            raise ValidationError({
                "end_date": "End date cannot be before start date."
            })
            
        # Normalize leave type
        if self.leave_type:
            self.leave_type = self.leave_type.strip().upper()

        # Validate leave type
        if (
            self.leave_type
            and not LeaveType.objects.filter(
                code=self.leave_type,
                is_active=True
            ).exists()
        ):
            raise ValidationError({
                "leave_type": "Invalid or inactive leave type."
            })

        # Half-day validation
        if self.duration == "HALF":

            if self.start_date != self.end_date:
                raise ValidationError({
                    "end_date": "Half-day leave must be for a single date."
                })

            if self.half_day_session not in ["FIRST", "SECOND"]:
                raise ValidationError({
                    "half_day_session": "Select FIRST or SECOND half."
                })

            # Half-day leave
            self.days = Decimal("0.5")

        # Full-day validation
        elif self.duration == "FULL":

            self.half_day_session = None

            holiday_dates = set(
                Holiday.objects.filter(
                    date__range=[self.start_date, self.end_date]
                ).values_list("date", flat=True)
            )

            working_days = 0
            current_date = self.start_date

            while current_date <= self.end_date:

                is_weekend = current_date.weekday() >= 5
                is_holiday = current_date in holiday_dates

                if not is_weekend and not is_holiday:
                    working_days += 1

                current_date += timedelta(days=1)

            if working_days == 0:
                raise ValidationError({
                    "start_date": (
                        "Selected dates do not contain a working day."
                    )
                })

            self.days = Decimal(str(working_days))

        else:
            raise ValidationError({
                "duration": "Use FULL or HALF."
            })

    def save(self, *args, **kwargs):

        self.clean()

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.employee.name} - {self.leave_type} - {self.status}"



class LeaveComment(models.Model):
    leave = models.ForeignKey(
        EmployeeLeave,
        on_delete=models.CASCADE,
        related_name="comments"
    )
    employee = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        related_name="leave_comments"
    )
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee.name} - Leave Comment"

# --------------------------------------------------
# EMPLOYEE LEAVE BALANCE TABLE
# --------------------------------------------------


class EmployeeLeaveBalance(models.Model):

    employee = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="leave_balances"
    )

    # Dynamic code from LeaveType table.

    leave_type = models.CharField(max_length=10, db_index=True)

    allocated_days = models.DecimalField(max_digits=6, decimal_places=1, default=0)

    used_days = models.DecimalField(max_digits=6, decimal_places=1, default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    @property
    def remaining_days(self):
        return self.allocated_days - self.used_days

    def clean(self):

        super().clean()

        if self.allocated_days < 0:
            raise ValidationError({"allocated_days": "Allocation cannot be negative."})

        if self.used_days < 0:
            raise ValidationError({"used_days": "Used leave cannot be negative."})

        if self.used_days > self.allocated_days:
            raise ValidationError(
                {"used_days": ("Used leave cannot exceed allocated leave.")}
            )

    class Meta:

        ordering = ["employee__name", "leave_type"]

        constraints = [
            models.UniqueConstraint(
                fields=["employee", "leave_type"], name="unique_employee_leave_type"
            ),
            models.CheckConstraint(
                condition=(
                    Q(allocated_days__gte=0)
                    & Q(used_days__gte=0)
                    & Q(used_days__lte=models.F("allocated_days"))
                ),
                name="leave_balance_valid_amounts",
            ),
        ]

    def __str__(self):
        return f"{self.employee.name} - {self.leave_type}"


# 8. Holiday Management Table
class Holiday(models.Model):
    holiday_name = models.CharField(max_length=150)
    date = models.DateField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date"]

    @property
    def day(self):
        return self.date.strftime("%A")

    def __str__(self):
        return f"{self.holiday_name} - {self.date}"


class Notification(models.Model):
    CATEGORY_CHOICES = [
        ("Leaves", "Leaves"),
        ("Attendance", "Attendance"),
        ("Jobs", "Jobs"),
        ("Candidates", "Candidates"),
        ("Feedback", "Feedback"),
        ("Security", "Security"),
        ("General", "General"),
    ]

    recipient = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        related_name="notifications",
        null=True,
        blank=True,
    )
    sender_name = models.CharField(max_length=150, blank=True, default="")
    title = models.CharField(max_length=200)
    message = models.TextField()
    category = models.CharField(
        max_length=30, choices=CATEGORY_CHOICES, default="General"
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Payroll(models.Model):
    STATUS_CHOICES = [
        ("Completed", "Completed"),
        ("Pending", "Pending"),
    ]

    employee = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="payroll_records"
    )

    ctc = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    salary_per_month = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="Pending")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.employee.name} - {self.status}"
