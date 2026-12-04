from django.db import models


class Job(models.Model):

    EMPLOYMENT_TYPE_CHOICES = [
        ("Full Time", "Full Time"),
        ("Part Time", "Part Time"),
        ("Contract", "Contract"),
        ("Internship", "Internship"),
    ]

    WORK_MODE_CHOICES = [
        ("Office", "Office"),
        ("Work from Home", "Work from Home"),
        ("Hybrid", "Hybrid"),
    ]

    STATUS_CHOICES = [
        ("Active", "Active"),
        ("Inactive", "Inactive"),
        ("Completed", "Completed"),
    ]

    department = models.CharField(max_length=100)
    title = models.CharField(max_length=150)
    location = models.CharField(max_length=150)

    salary = models.DecimalField(max_digits=12, decimal_places=2)

    employment_type = models.CharField(max_length=30, choices=EMPLOYMENT_TYPE_CHOICES)

    work_mode = models.CharField(max_length=30, choices=WORK_MODE_CHOICES)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="Active")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title
