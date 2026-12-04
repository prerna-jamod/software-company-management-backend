from django.urls import path
from . import views
from projects.views import employee_projects

urlpatterns = [
    # Employee APIs
    path("", views.employee_list, name="employee-list"),
    path("filter/", views.employee_filter, name="employee-filter"),
    path("filter/office/", views.office_employees, name="office-employees"),
    path("filter/remote/", views.remote_employees, name="remote-employees"),
    # Attendance
    path(
        "<int:employee_id>/attendance/",
        views.employee_attendance,
        name="employee-attendance",
    ),
    path(
        "work-status/",
        views.work_status,
        name="work-status",
    ),
    path("clock-in/", views.clock_in, name="clock-in"),
    path("clock-out/", views.clock_out, name="clock-out"),
    path("breaks/", views.manage_break, name="manage-break"),
    # Projects
    path(
        "<int:employee_id>/projects/",
        employee_projects,
        name="employee-projects",
    ),
    # Leave Types
    path(
        "leave-types/",
        views.leave_types,
        name="leave-types",
    ),
    # All Employee Leave Balances
    path(
        "leave-balances/",
        views.all_employee_leave_balances,
        name="all-employee-leave-balances",
    ),
    # Employee Leave Balance
    path(
        "leave-balance/<int:employee_id>/",
        views.employee_leave_balance,
        name="employee-leave-balance",
    ),
    # Create / Update Employee Leave Allocation
    path(
        "leave-balances/<int:employee_id>/",
        views.manage_employee_leave_balance,
        name="manage-employee-leave-balance",
    ),
    # Employee Leave Application / History
    path(
        "<int:employee_id>/leaves/",
        views.employee_leave_list,
        name="employee-leave-list",
    ),
    # Approve / Reject / Delete Leave
    path(
        "leaves/<int:leave_id>/",
        views.employee_leave_detail,
        name="employee-leave-detail",
    ),
    # Employee Detail
    path(
        "<int:employee_id>/",
        views.employee_detail,
        name="employee-detail",
    ),
    # Holidays
    path(
        "holidays/",
        views.holiday_list,
        name="holiday-list",
    ),
    # Notifications
    path(
        "notifications/",
        views.notification_list,
        name="notification-list",
    ),
    path(
        "notifications/<int:notification_id>/",
        views.notification_detail,
        name="notification-detail",
    ),
    # Departments
    path(
        "departments/",
        views.all_departments,
        name="all-departments",
    ),
    path(
        "departments/<str:department_name>/employees/",
        views.department_employees,
        name="department-employees",
    ),
    # Payroll
    path("payroll/", views.payroll_list, name="payroll-list"),
    path("payroll/export/", views.payroll_export, name="payroll-export"),
    path("payroll/<int:pk>/", views.payroll_detail, name="payroll-detail"),
]
