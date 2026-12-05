from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone


def clean_required_text(value: str, field_label: str) -> str:
    """Strip whitespace and ensure required text fields are non-empty."""
    cleaned = (value or '').strip()
    if not cleaned:
        raise ValidationError(f'{field_label} cannot be blank.')
    return cleaned


def validate_application_date(value: date) -> date:
    """Ensure an application date is not set in the future."""
    if value and value > timezone.localdate():
        raise ValidationError('Application date cannot be in the future.')
    return value


def validate_follow_up_date(application_date: date | None, follow_up_date: date | None) -> None:
    """Ensure follow-up date is not earlier than the application date."""
    if application_date and follow_up_date and follow_up_date < application_date:
        raise ValidationError('Follow-up date cannot be earlier than the application date.')
