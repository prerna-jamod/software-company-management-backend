from django.db import models


class Candidate(models.Model):

    STATUS_CHOICES = [
        ("Selected", "Selected"),
        ("In Process", "In Process"),
        ("Rejected", "Rejected"),
    ]

    candidate_name = models.CharField(max_length=100)
    applied_for = models.CharField(max_length=100)
    applied_date = models.DateField()
    email = models.EmailField()
    mobile_number = models.CharField(max_length=20)

    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="In Process"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.candidate_name
