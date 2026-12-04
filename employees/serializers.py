from datetime import datetime, timedelta

from rest_framework import serializers
from .models import Payroll
from decimal import Decimal
from .models import EmployeeLeaveBalance, Holiday

from .models import (
    Employees,
    EmployeePersonalInfo,
    EmployeeProfessionalInfo,
    EmployeeDocument,
    EmployeeAccountAccess,
    EmployeeAttendance,
    EmployeeLeave,
    LeaveType,
)


class EmployeeDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeeDocument
        fields = [
            "id",
            "document_type",
            "file",
            "uploaded_at",
        ]
        read_only_fields = ["id", "uploaded_at"]


class EmployeePersonalInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeePersonalInfo
        exclude = ["employee"]


class EmployeeProfessionalInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeeProfessionalInfo
        exclude = ["employee"]


class EmployeeAccountAccessSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeeAccountAccess
        exclude = ["employee"]


# Employee profile serializer


class EmployeeSerializer(serializers.ModelSerializer):
    personal_info = EmployeePersonalInfoSerializer(read_only=True)
    professional_info = EmployeeProfessionalInfoSerializer(read_only=True)
    account_access = EmployeeAccountAccessSerializer(read_only=True)
    documents = EmployeeDocumentSerializer(many=True, read_only=True)

    profile_image = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = Employees
        fields = "__all__"

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")

        if instance.profile_image and request:
            data["profile_image"] = request.build_absolute_uri(
                instance.profile_image.url
            )

        return data


# Attendance serializer
class EmployeeAttendanceSerializer(serializers.ModelSerializer):

    attendance_date = serializers.DateField(format="%B %d, %Y")

    check_in = serializers.TimeField(format="%I:%M %p", allow_null=True, required=False)

    check_out = serializers.TimeField(
        format="%I:%M %p", allow_null=True, required=False
    )

    break_duration = serializers.SerializerMethodField()
    working_hours = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeAttendance
        fields = [
            "id",
            "attendance_date",
            "check_in",
            "check_out",
            "break_duration",
            "working_hours",
            "status",
            "break_minutes",
        ]
        read_only_fields = [
            "id",
            "break_duration",
            "working_hours",
        ]

    def get_break_duration(self, obj):
        hours, minutes = divmod(obj.break_minutes, 60)
        return f"{hours:02d}:{minutes:02d} Min"

    def get_working_hours(self, obj):

        # Incomplete or absent attendance
        if (
            obj.status in ["Absent", "Leave"]
            or obj.check_in is None
            or obj.check_out is None
        ):
            return "00:00 Hrs"

        start = datetime.combine(obj.attendance_date, obj.check_in)

        end = datetime.combine(obj.attendance_date, obj.check_out)

        # Support shifts ending after midnight
        if end < start:
            end += timedelta(days=1)

        total_seconds = int((end - start).total_seconds())

        # Deduct break duration
        total_seconds -= obj.break_minutes * 60
        total_seconds = max(0, total_seconds)

        total_minutes = total_seconds // 60
        hours, minutes = divmod(total_minutes, 60)

        return f"{hours:02d}:{minutes:02d} Hrs"


class EmployeeLeaveSerializer(serializers.ModelSerializer):

    employee_name = serializers.CharField(source="employee.name", read_only=True)
    employee_email = serializers.EmailField(source="employee.email", read_only=True)
    designation = serializers.CharField(source="employee.designation", read_only=True)

    class Meta:
        model = EmployeeLeave
        fields = [
            "id",
            "employee",
            "employee_name",
            "employee_email",
            "designation",
            "leave_type",
            "applied_date",
            "start_date",
            "end_date",
            "duration",
            "half_day_session",
            "days",
            "reporting_manager",
            "status",
            "reason",
        ]

        read_only_fields = [
            "id",
            "employee",
            "employee_name",
            "employee_email",
            "designation",
            "applied_date",
            "days",
            "status",
        ]

    def validate(self, data):

        employee = self.context.get("employee")

        if employee is None and self.instance:
            employee = self.instance.employee

        if employee is None:
            raise serializers.ValidationError("Employee information is required.")

        # Dynamic leave type validation
        leave_type = data.get("leave_type", getattr(self.instance, "leave_type", None))

        if not leave_type:
            raise serializers.ValidationError({"leave_type": "Leave type is required."})

        leave_type = str(leave_type).strip().upper()

        if not LeaveType.objects.filter(code=leave_type, is_active=True).exists():
            raise serializers.ValidationError(
                {"leave_type": "Invalid or inactive leave type."}
            )

        data["leave_type"] = leave_type

        start_date = data.get("start_date", getattr(self.instance, "start_date", None))

        end_date = data.get("end_date", getattr(self.instance, "end_date", None))

        duration = data.get("duration", getattr(self.instance, "duration", "FULL"))

        half_day_session = data.get(
            "half_day_session", getattr(self.instance, "half_day_session", None)
        )

        if not start_date or not end_date:
            raise serializers.ValidationError("Start date and end date are required.")

        if end_date < start_date:
            raise serializers.ValidationError(
                {"end_date": "End date cannot be before start date."}
            )

        if duration == "HALF":

            if start_date != end_date:
                raise serializers.ValidationError(
                    {"duration": "Half-day leave is allowed for one date only."}
                )

            if half_day_session not in ["FIRST", "SECOND"]:
                raise serializers.ValidationError(
                    {"half_day_session": "Select First Half or Second Half."}
                )

        elif duration == "FULL":

            if half_day_session:
                raise serializers.ValidationError(
                    {"half_day_session": "Half-day session is only for half-day leave."}
                )

        else:
            raise serializers.ValidationError({"duration": "Use FULL or HALF."})

        # Get holidays from database
        holiday_dates = set(
            Holiday.objects.filter(date__range=(start_date, end_date)).values_list(
                "date", flat=True
            )
        )

        # Count working days only
        working_days = 0
        current_date = start_date

        while current_date <= end_date:

            is_weekend = current_date.weekday() >= 5
            is_holiday = current_date in holiday_dates

            if not is_weekend and not is_holiday:
                working_days += 1

            current_date += timedelta(days=1)

        if working_days == 0:
            raise serializers.ValidationError(
                {"start_date": "Selected dates do not contain a working day."}
            )

        if duration == "HALF":
            calculated_days = Decimal("0.5")
        else:
            calculated_days = Decimal(str(working_days))

        # Check overlapping pending/approved leaves
        overlapping_leaves = EmployeeLeave.objects.filter(
            employee=employee,
            status__in=["Pending", "Approved"],
            start_date__lte=end_date,
            end_date__gte=start_date,
        )

        if self.instance:
            overlapping_leaves = overlapping_leaves.exclude(id=self.instance.id)

        if overlapping_leaves.exists():
            raise serializers.ValidationError(
                {
                    "start_date": (
                        "You already have a pending or approved leave "
                        "for overlapping dates."
                    )
                }
            )

        data["days"] = calculated_days

        return data


class PayrollSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.name", read_only=True)

    designation = serializers.CharField(source="employee.designation", read_only=True)

    department = serializers.CharField(source="employee.department", read_only=True)

    class Meta:
        model = Payroll
        fields = [
            "id",
            "employee",
            "employee_name",
            "designation",
            "department",
            "ctc",
            "salary_per_month",
            "deduction",
            "status",
            "created_at",
            "updated_at",
        ]


class EmployeeLeaveBalanceSerializer(serializers.ModelSerializer):

    employee_name = serializers.CharField(source="employee.name", read_only=True)

    employee_email = serializers.EmailField(source="employee.email", read_only=True)

    remaining_days = serializers.DecimalField(
        max_digits=7, decimal_places=1, read_only=True
    )

    leave_type_name = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeLeaveBalance
        fields = [
            "id",
            "employee",
            "employee_name",
            "employee_email",
            "leave_type",
            "leave_type_name",
            "allocated_days",
            "used_days",
            "remaining_days",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "used_days",
            "created_at",
            "updated_at",
        ]

    def get_leave_type_name(self, obj):
        leave_type = LeaveType.objects.filter(code=obj.leave_type).first()

        return leave_type.name if leave_type else obj.leave_type
