from django import forms
from django.core.exceptions import ValidationError

from .models import Application
from .validators import (
    clean_required_text,
    validate_application_date,
    validate_follow_up_date,
)


class ApplicationForm(forms.ModelForm):
    application_date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    follow_up_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date'}),
    )

    class Meta:
        model = Application
        fields = [
            'company_name',
            'role',
            'location',
            'application_date',
            'status',
            'notes',
            'follow_up_date',
            'follow_up_notes',
        ]
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 3}),
            'follow_up_notes': forms.Textarea(attrs={'rows': 2}),
        }

    def clean_company_name(self):
        return clean_required_text(self.cleaned_data.get('company_name', ''), 'Company name')

    def clean_role(self):
        return clean_required_text(self.cleaned_data.get('role', ''), 'Role')

    def clean_location(self):
        return (self.cleaned_data.get('location') or '').strip()

    def clean_notes(self):
        return (self.cleaned_data.get('notes') or '').strip()

    def clean_follow_up_notes(self):
        return (self.cleaned_data.get('follow_up_notes') or '').strip()

    def clean_application_date(self):
        return validate_application_date(self.cleaned_data.get('application_date'))

    def clean(self):
        cleaned_data = super().clean()
        application_date = cleaned_data.get('application_date')
        follow_up_date = cleaned_data.get('follow_up_date')
        try:
            validate_follow_up_date(application_date, follow_up_date)
        except ValidationError as exc:
            self.add_error('follow_up_date', exc)
        return cleaned_data


class CSVImportForm(forms.Form):
    file = forms.FileField(
        help_text='Upload a UTF-8 CSV file with columns: company_name, role, application_date (YYYY-MM-DD).',
    )

    def clean_file(self):
        uploaded_file = self.cleaned_data['file']
        if not uploaded_file.name.lower().endswith('.csv'):
            raise ValidationError('Please upload a .csv file.')
        if uploaded_file.size == 0:
            raise ValidationError('The uploaded CSV file is empty.')
        if uploaded_file.size > 2 * 1024 * 1024:
            raise ValidationError('CSV file size must not exceed 2 MB.')
        return uploaded_file
