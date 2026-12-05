from django.contrib import admin

from .models import Application, ApplicationStatusHistory


class ApplicationStatusHistoryInline(admin.TabularInline):
    model = ApplicationStatusHistory
    extra = 0
    readonly_fields = ('previous_status', 'new_status', 'changed_at')
    can_delete = False


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ('company_name', 'role', 'user', 'status', 'application_date', 'follow_up_date')
    list_filter = ('status', 'application_date', 'follow_up_date')
    search_fields = ('company_name', 'role', 'user__username')
    inlines = [ApplicationStatusHistoryInline]


@admin.register(ApplicationStatusHistory)
class ApplicationStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ('application', 'previous_status', 'new_status', 'changed_at')
    list_filter = ('new_status', 'changed_at')
    readonly_fields = ('application', 'previous_status', 'new_status', 'changed_at')
