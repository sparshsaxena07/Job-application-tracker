from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class Application(models.Model):
    APPLICATION_STATUS_APPLIED = 'A'
    APPLICATION_STATUS_INTERVIEW = 'I'
    APPLICATION_STATUS_REJECTED = 'R'
    APPLICATION_STATUS_OFFER = 'O'

    APPLICATION_STATUS = [
        (APPLICATION_STATUS_APPLIED, 'Applied'),
        (APPLICATION_STATUS_INTERVIEW, 'Interview'),
        (APPLICATION_STATUS_REJECTED, 'Rejected'),
        (APPLICATION_STATUS_OFFER, 'Offer'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='applications',
    )
    company_name = models.CharField(max_length=255)
    role = models.CharField(max_length=255)
    location = models.CharField(max_length=255, blank=True)
    application_date = models.DateField()
    status = models.CharField(
        max_length=1,
        choices=APPLICATION_STATUS,
        default=APPLICATION_STATUS_APPLIED,
    )
    notes = models.TextField(blank=True)
    follow_up_date = models.DateField(null=True, blank=True)
    follow_up_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at'], name='app_user_created_idx'),
            models.Index(fields=['user', 'status'], name='app_user_status_idx'),
            models.Index(fields=['user', 'follow_up_date'], name='app_user_followup_idx'),
            models.Index(fields=['user', '-application_date'], name='app_user_appdate_idx'),
            models.Index(fields=['user', '-updated_at'], name='app_user_updated_idx'),
        ]

    @property
    def is_follow_up_overdue(self) -> bool:
        """Return True when a follow-up date is scheduled in the past."""
        return bool(self.follow_up_date and self.follow_up_date < timezone.localdate())

    @property
    def is_follow_up_upcoming(self) -> bool:
        """Return True when a follow-up date is today or in the future."""
        return bool(self.follow_up_date and self.follow_up_date >= timezone.localdate())

    def __str__(self) -> str:
        return f'{self.company_name} - {self.role}'


class ApplicationStatusHistory(models.Model):
    application = models.ForeignKey(
        Application,
        on_delete=models.CASCADE,
        related_name='status_history',
    )
    previous_status = models.CharField(
        max_length=1,
        choices=Application.APPLICATION_STATUS,
        null=True,
        blank=True,
    )
    new_status = models.CharField(
        max_length=1,
        choices=Application.APPLICATION_STATUS,
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-changed_at', '-id']
        verbose_name_plural = 'application status histories'
        indexes = [
            models.Index(fields=['application', '-changed_at'], name='hist_app_changed_idx'),
        ]

    def __str__(self) -> str:
        prev = self.previous_status or 'NEW'
        return f'{self.application} ({prev} -> {self.new_status})'
