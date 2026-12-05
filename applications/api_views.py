from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from rest_framework import generics, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Application
from .permissions import IsOwner
from .serializers import (
    ApplicationDetailSerializer,
    ApplicationSerializer,
    ApplicationStatusHistorySerializer,
    ApplicationStatusUpdateSerializer,
    CSVImportSerializer,
    UserRegistrationSerializer,
)
from .services import (
    VALID_STATUS_CODES,
    change_application_status,
    export_applications_to_csv,
    get_dashboard_stats,
    get_follow_up_queryset,
    import_applications_from_csv,
)


class RegisterAPIView(generics.CreateAPIView):
    """Register a new user and return an API auth token."""

    permission_classes = [AllowAny]
    serializer_class = UserRegistrationSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                },
                'token': token.key,
            },
            status=status.HTTP_201_CREATED,
        )


class ApplicationViewSet(viewsets.ModelViewSet):
    """REST API for managing the authenticated user's job applications."""

    permission_classes = [IsAuthenticated, IsOwner]
    search_fields = ['company_name', 'role']
    ordering_fields = ['application_date', 'updated_at', 'created_at', 'follow_up_date']
    ordering = ['-created_at', '-id']

    def get_queryset(self):
        queryset = Application.objects.filter(user=self.request.user)
        if self.action == 'retrieve':
            queryset = queryset.prefetch_related('status_history')

        status_param = self.request.query_params.get('status')
        if status_param:
            normalized = status_param.strip().upper()
            if normalized not in VALID_STATUS_CODES:
                raise DRFValidationError(
                    {'status': f"Invalid status '{status_param}'. Valid options: A, I, R, O."}
                )
            queryset = queryset.filter(status=normalized)

        return queryset

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ApplicationDetailSerializer
        if self.action == 'update_status':
            return ApplicationStatusUpdateSerializer
        if self.action == 'import_csv':
            return CSVImportSerializer
        return ApplicationSerializer

    @action(detail=True, methods=['patch', 'post'], url_path='status')
    def update_status(self, request, pk=None):
        """Atomically update an application's status and record transition history."""
        application = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        updated_app, changed = change_application_status(
            application,
            serializer.validated_data['status'],
        )
        updated_app = (
            Application.objects.filter(pk=updated_app.pk)
            .prefetch_related('status_history')
            .get()
        )
        payload = ApplicationDetailSerializer(updated_app).data
        payload['status_changed'] = changed
        return Response(payload, status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='history')
    def history(self, request, pk=None):
        """Return status change history for a specific application owned by the user."""
        application = self.get_object()
        history_qs = application.status_history.all()
        page = self.paginate_queryset(history_qs)
        if page is not None:
            serializer = ApplicationStatusHistorySerializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = ApplicationStatusHistorySerializer(history_qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='stats')
    def stats(self, request):
        """Return aggregated dashboard statistics for the authenticated user."""
        return Response(get_dashboard_stats(request.user), status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='follow-ups')
    def follow_ups(self, request):
        """Return follow-up applications (upcoming by default, or overdue/all via ?scope=)."""
        scope = request.query_params.get('scope', 'upcoming').strip().lower()
        if scope not in {'upcoming', 'overdue', 'all'}:
            raise DRFValidationError(
                {'scope': "Invalid scope. Valid options: upcoming, overdue, all."}
            )
        queryset = get_follow_up_queryset(request.user, scope=scope)
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = ApplicationSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = ApplicationSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='export')
    def export_csv(self, request):
        """Export the authenticated user's applications (with active filters) as CSV."""
        queryset = self.filter_queryset(self.get_queryset())
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="applications.csv"'
        export_applications_to_csv(queryset, response)
        return response

    @action(
        detail=False,
        methods=['post'],
        url_path='import',
        parser_classes=[MultiPartParser, FormParser],
    )
    def import_csv(self, request):
        """Import applications from an uploaded CSV file for the authenticated user."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            summary = import_applications_from_csv(
                request.user,
                serializer.validated_data['file'],
            )
        except DjangoValidationError as exc:
            return Response(
                {'detail': exc.messages[0], 'errors': exc.messages},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if summary['created_count'] == 0 and summary['failed_count'] > 0:
            return Response(summary, status=status.HTTP_400_BAD_REQUEST)
        if summary['failed_count'] > 0:
            return Response(summary, status=status.HTTP_200_OK)
        return Response(summary, status=status.HTTP_201_CREATED)
