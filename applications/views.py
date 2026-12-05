from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ApplicationForm, CSVImportForm
from .models import Application
from .services import (
    VALID_STATUS_CODES,
    create_application_with_history,
    export_applications_to_csv,
    filter_applications_queryset,
    get_dashboard_stats,
    get_follow_up_queryset,
    import_applications_from_csv,
    update_application_with_history,
)


@login_required
def dashboard(request):
    """Display paginated applications, filters, stats, and follow-up reminders."""
    raw_status = request.GET.get('status', '').strip().upper()
    status_filter = raw_status if raw_status in VALID_STATUS_CODES else ''
    query = request.GET.get('q', '').strip()

    applications = filter_applications_queryset(
        request.user,
        status_filter=status_filter,
        query=query,
    )
    stats = get_dashboard_stats(request.user)
    follow_ups = get_follow_up_queryset(request.user, scope='all')[:5]

    paginator = Paginator(applications, 5)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'applications/dashboard.html',
        {
            'page_obj': page_obj,
            'current_status': status_filter,
            'query': query,
            'statuses': Application.APPLICATION_STATUS,
            'total_count': stats['total_count'],
            'stats_dict': stats['status_counts'],
            'interview_rate': stats['interview_rate'],
            'offer_rate': stats['offer_rate'],
            'upcoming_follow_ups_count': stats['upcoming_follow_ups_count'],
            'overdue_follow_ups_count': stats['overdue_follow_ups_count'],
            'follow_ups': follow_ups,
        },
    )


@login_required
def application_detail(request, pk):
    """Display application details, follow-up info, and status change history."""
    application = get_object_or_404(
        Application.objects.prefetch_related('status_history'),
        pk=pk,
        user=request.user,
    )
    return render(
        request,
        'applications/application_detail.html',
        {
            'application': application,
            'status_history': application.status_history.all(),
        },
    )


@login_required
def create_application(request):
    """Create a new application and record its initial status history."""
    if request.method == 'POST':
        form = ApplicationForm(request.POST)
        if form.is_valid():
            create_application_with_history(request.user, form.cleaned_data)
            messages.success(request, 'Application added successfully.')
            return redirect('dashboard')
    else:
        form = ApplicationForm()
    return render(request, 'applications/create_application.html', {'form': form})


@login_required
def edit_application(request, pk):
    """Edit an existing application owned by the authenticated user."""
    application = get_object_or_404(Application, pk=pk, user=request.user)
    if request.method == 'POST':
        form = ApplicationForm(request.POST, instance=application)
        if form.is_valid():
            update_application_with_history(application, form.cleaned_data)
            messages.success(request, 'Application updated successfully.')
            return redirect('dashboard')
    else:
        form = ApplicationForm(instance=application)
    return render(
        request,
        'applications/edit_application.html',
        {'form': form, 'application': application},
    )


@login_required
def delete_application(request, pk):
    """Delete an application owned by the authenticated user after confirmation."""
    application = get_object_or_404(Application, pk=pk, user=request.user)
    if request.method == 'POST':
        application.delete()
        messages.success(request, 'Application deleted successfully.')
        return redirect('dashboard')

    return render(request, 'applications/confirm_delete.html', {'application': application})


@login_required
def export_applications_csv_view(request):
    """Export the authenticated user's filtered applications as a CSV download."""
    raw_status = request.GET.get('status', '').strip().upper()
    status_filter = raw_status if raw_status in VALID_STATUS_CODES else ''
    query = request.GET.get('q', '').strip()

    queryset = filter_applications_queryset(
        request.user,
        status_filter=status_filter,
        query=query,
    )
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="applications.csv"'
    export_applications_to_csv(queryset, response)
    return response


@login_required
def import_applications_csv_view(request):
    """Upload and import applications from a CSV file with per-row validation."""
    import_summary = None
    if request.method == 'POST':
        form = CSVImportForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                import_summary = import_applications_from_csv(
                    request.user,
                    form.cleaned_data['file'],
                )
            except ValidationError as exc:
                form.add_error('file', exc)
            else:
                if import_summary['created_count'] > 0 and import_summary['failed_count'] == 0:
                    messages.success(
                        request,
                        f"Imported {import_summary['created_count']} application(s) successfully.",
                    )
                elif import_summary['created_count'] > 0:
                    messages.success(
                        request,
                        (
                            f"Imported {import_summary['created_count']} application(s); "
                            f"{import_summary['failed_count']} row(s) failed validation."
                        ),
                    )
                else:
                    messages.error(request, 'No applications were imported. Please review the row errors.')
    else:
        form = CSVImportForm()

    return render(
        request,
        'applications/import_applications.html',
        {'form': form, 'import_summary': import_summary},
    )
