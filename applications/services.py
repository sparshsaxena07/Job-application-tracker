import csv
import io
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from .models import Application, ApplicationStatusHistory
from .validators import (
    clean_required_text,
    validate_application_date,
    validate_follow_up_date,
)

VALID_STATUS_CODES = {code for code, _ in Application.APPLICATION_STATUS}
STATUS_INPUT_MAP = {
    **{code.lower(): code for code, _ in Application.APPLICATION_STATUS},
    **{label.lower(): code for code, label in Application.APPLICATION_STATUS},
}
ALLOWED_ORDERINGS = {
    'application_date',
    '-application_date',
    'updated_at',
    '-updated_at',
    'created_at',
    '-created_at',
    'follow_up_date',
    '-follow_up_date',
}
CSV_REQUIRED_COLUMNS = {'company_name', 'role', 'application_date'}
CSV_EXPORT_HEADERS = [
    'company_name',
    'role',
    'location',
    'status',
    'application_date',
    'follow_up_date',
    'follow_up_notes',
    'notes',
]


@transaction.atomic
def create_application_with_history(user, data: dict) -> Application:
    """Create an Application and record its initial status history atomically."""
    application = Application.objects.create(user=user, **data)
    ApplicationStatusHistory.objects.create(
        application=application,
        previous_status=None,
        new_status=application.status,
    )
    return application


@transaction.atomic
def update_application_with_history(application: Application, data: dict) -> Application:
    """Update an Application and record status transition only if status changed."""
    locked_app = Application.objects.select_for_update().get(pk=application.pk)
    previous_status = locked_app.status

    for field, value in data.items():
        setattr(locked_app, field, value)
    locked_app.save()

    if locked_app.status != previous_status:
        ApplicationStatusHistory.objects.create(
            application=locked_app,
            previous_status=previous_status,
            new_status=locked_app.status,
        )
    return locked_app


@transaction.atomic
def change_application_status(application: Application, new_status: str) -> tuple[Application, bool]:
    """Update only the application status atomically, preventing duplicate history rows."""
    if new_status not in VALID_STATUS_CODES:
        raise ValidationError(f'Invalid status: {new_status}')

    locked_app = Application.objects.select_for_update().get(pk=application.pk)
    previous_status = locked_app.status
    if previous_status == new_status:
        return locked_app, False

    locked_app.status = new_status
    locked_app.save(update_fields=['status', 'updated_at'])
    ApplicationStatusHistory.objects.create(
        application=locked_app,
        previous_status=previous_status,
        new_status=new_status,
    )
    return locked_app, True


def filter_applications_queryset(
    user,
    status_filter: str = '',
    query: str = '',
    ordering: str = '-created_at',
):
    """Return a filtered and ordered queryset scoped to the given user."""
    queryset = Application.objects.filter(user=user)

    normalized_status = (status_filter or '').strip().upper()
    if normalized_status in VALID_STATUS_CODES:
        queryset = queryset.filter(status=normalized_status)

    cleaned_query = (query or '').strip()
    if cleaned_query:
        queryset = queryset.filter(
            Q(company_name__icontains=cleaned_query) | Q(role__icontains=cleaned_query)
        )

    order_field = ordering if ordering in ALLOWED_ORDERINGS else '-created_at'
    return queryset.order_by(order_field, '-id')


def get_follow_up_queryset(user, scope: str = 'upcoming'):
    """Return follow-up applications for the user, filtered by upcoming/overdue/all."""
    today = timezone.localdate()
    queryset = Application.objects.filter(user=user, follow_up_date__isnull=False)

    if scope == 'upcoming':
        queryset = queryset.filter(follow_up_date__gte=today)
    elif scope == 'overdue':
        queryset = queryset.filter(follow_up_date__lt=today)

    return queryset.order_by('follow_up_date', 'id')


def get_dashboard_stats(user) -> dict:
    """Compute application counts, conversion rates, and follow-up counts via ORM aggregation."""
    status_counts = {code: 0 for code, _ in Application.APPLICATION_STATUS}
    status_rows = (
        Application.objects.filter(user=user)
        .values('status')
        .annotate(count=Count('id'))
    )
    for row in status_rows:
        status_counts[row['status']] = row['count']

    total_count = sum(status_counts.values())
    interview_count = status_counts[Application.APPLICATION_STATUS_INTERVIEW]
    offer_count = status_counts[Application.APPLICATION_STATUS_OFFER]
    interview_rate = round((interview_count / total_count) * 100, 2) if total_count else 0.0
    offer_rate = round((offer_count / total_count) * 100, 2) if total_count else 0.0

    today = timezone.localdate()
    follow_up_counts = Application.objects.filter(
        user=user,
        follow_up_date__isnull=False,
    ).aggregate(
        upcoming_count=Count('id', filter=Q(follow_up_date__gte=today)),
        overdue_count=Count('id', filter=Q(follow_up_date__lt=today)),
    )

    return {
        'total_count': total_count,
        'status_counts': status_counts,
        'interview_rate': interview_rate,
        'offer_rate': offer_rate,
        'upcoming_follow_ups_count': follow_up_counts['upcoming_count'],
        'overdue_follow_ups_count': follow_up_counts['overdue_count'],
    }


def _parse_iso_date(raw_value: str, field_name: str) -> date:
    """Parse a YYYY-MM-DD date string or raise ValidationError."""
    try:
        return date.fromisoformat(raw_value.strip())
    except ValueError as exc:
        raise ValidationError(f'{field_name} must be in YYYY-MM-DD format.') from exc


def _validate_csv_row(raw_row: dict) -> dict:
    """Validate and normalize a single CSV row into Application field data."""
    row = {
        (key.strip().lower() if key else ''): (value.strip() if value is not None else '')
        for key, value in raw_row.items()
    }
    errors = []

    try:
        company_name = clean_required_text(row.get('company_name', ''), 'company_name')
        if len(company_name) > 255:
            raise ValidationError('company_name cannot exceed 255 characters.')
    except ValidationError as exc:
        company_name = ''
        errors.extend(exc.messages)

    try:
        role = clean_required_text(row.get('role', ''), 'role')
        if len(role) > 255:
            raise ValidationError('role cannot exceed 255 characters.')
    except ValidationError as exc:
        role = ''
        errors.extend(exc.messages)

    location = row.get('location', '')
    if len(location) > 255:
        errors.append('location cannot exceed 255 characters.')

    raw_app_date = row.get('application_date', '')
    application_date = None
    if not raw_app_date:
        errors.append('application_date is required.')
    else:
        try:
            application_date = validate_application_date(_parse_iso_date(raw_app_date, 'application_date'))
        except ValidationError as exc:
            errors.extend(exc.messages)

    raw_status = row.get('status', '')
    if not raw_status:
        status_code = Application.APPLICATION_STATUS_APPLIED
    else:
        status_code = STATUS_INPUT_MAP.get(raw_status.lower())
        if not status_code:
            errors.append(
                f"Invalid status '{raw_status}'. Expected A/I/R/O or Applied/Interview/Rejected/Offer."
            )

    raw_follow_up_date = row.get('follow_up_date', '')
    follow_up_date = None
    if raw_follow_up_date:
        try:
            follow_up_date = _parse_iso_date(raw_follow_up_date, 'follow_up_date')
            validate_follow_up_date(application_date, follow_up_date)
        except ValidationError as exc:
            errors.extend(exc.messages)

    if errors:
        raise ValidationError(errors)

    return {
        'company_name': company_name,
        'role': role,
        'location': location,
        'application_date': application_date,
        'status': status_code,
        'notes': row.get('notes', ''),
        'follow_up_date': follow_up_date,
        'follow_up_notes': row.get('follow_up_notes', ''),
    }


def import_applications_from_csv(user, uploaded_file) -> dict:
    """Validate and import job applications from an uploaded CSV file for the given user."""
    uploaded_file.seek(0)
    try:
        decoded = uploaded_file.read().decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValidationError('CSV file must be UTF-8 encoded.') from exc

    text_stream = io.StringIO(decoded)
    reader = csv.DictReader(text_stream)
    if not reader.fieldnames:
        raise ValidationError('CSV file is missing a header row.')

    normalized_headers = {h.strip().lower() for h in reader.fieldnames if h and h.strip()}
    missing_columns = sorted(CSV_REQUIRED_COLUMNS - normalized_headers)
    if missing_columns:
        raise ValidationError(
            f"Missing required CSV columns: {', '.join(missing_columns)}."
        )

    total_rows = 0
    created_count = 0
    row_errors = []

    for row_number, raw_row in enumerate(reader, start=2):
        # Skip completely empty trailing lines in CSV exports.
        if not any((v or '').strip() for v in raw_row.values()):
            continue

        total_rows += 1
        try:
            cleaned_data = _validate_csv_row(raw_row)
        except ValidationError as exc:
            row_errors.append({'row': row_number, 'errors': exc.messages})
            continue

        create_application_with_history(user, cleaned_data)
        created_count += 1

    return {
        'total_rows': total_rows,
        'created_count': created_count,
        'failed_count': len(row_errors),
        'errors': row_errors,
    }


def export_applications_to_csv(queryset, output_buffer) -> None:
    """Write applications from a queryset into a file-like text buffer as CSV."""
    writer = csv.writer(output_buffer)
    writer.writerow(CSV_EXPORT_HEADERS)
    for app in queryset.iterator(chunk_size=500):
        writer.writerow([
            app.company_name,
            app.role,
            app.location,
            app.get_status_display(),
            app.application_date.isoformat(),
            app.follow_up_date.isoformat() if app.follow_up_date else '',
            app.follow_up_notes,
            app.notes,
        ])
