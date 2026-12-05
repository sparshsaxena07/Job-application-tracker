from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Application, ApplicationStatusHistory
from .services import create_application_with_history, update_application_with_history
from .validators import (
    clean_required_text,
    validate_application_date,
    validate_follow_up_date,
)


class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, style={'input_type': 'password'})

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'password']
        read_only_fields = ['id']

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        return User.objects.create_user(
            username=validated_data['username'],
            email=validated_data.get('email', ''),
            password=validated_data['password'],
        )


class ApplicationStatusHistorySerializer(serializers.ModelSerializer):
    previous_status_display = serializers.CharField(
        source='get_previous_status_display',
        read_only=True,
        allow_null=True,
    )
    new_status_display = serializers.CharField(
        source='get_new_status_display',
        read_only=True,
    )

    class Meta:
        model = ApplicationStatusHistory
        fields = [
            'id',
            'previous_status',
            'previous_status_display',
            'new_status',
            'new_status_display',
            'changed_at',
        ]
        read_only_fields = fields


class ApplicationSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    is_follow_up_overdue = serializers.BooleanField(read_only=True)

    class Meta:
        model = Application
        fields = [
            'id',
            'company_name',
            'role',
            'location',
            'application_date',
            'status',
            'status_display',
            'notes',
            'follow_up_date',
            'follow_up_notes',
            'is_follow_up_overdue',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'status_display',
            'is_follow_up_overdue',
            'created_at',
            'updated_at',
        ]

    def validate_company_name(self, value):
        try:
            return clean_required_text(value, 'company_name')
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_role(self, value):
        try:
            return clean_required_text(value, 'role')
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_application_date(self, value):
        try:
            return validate_application_date(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate(self, attrs):
        app_date = attrs.get(
            'application_date',
            self.instance.application_date if self.instance else None,
        )
        follow_up_date = attrs.get(
            'follow_up_date',
            self.instance.follow_up_date if self.instance else None,
        )
        try:
            validate_follow_up_date(app_date, follow_up_date)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'follow_up_date': exc.messages})
        return attrs

    def create(self, validated_data):
        return create_application_with_history(self.context['request'].user, validated_data)

    def update(self, instance, validated_data):
        return update_application_with_history(instance, validated_data)


class ApplicationDetailSerializer(ApplicationSerializer):
    status_history = ApplicationStatusHistorySerializer(many=True, read_only=True)

    class Meta(ApplicationSerializer.Meta):
        fields = [*ApplicationSerializer.Meta.fields, 'status_history']
        read_only_fields = [*ApplicationSerializer.Meta.read_only_fields, 'status_history']


class ApplicationStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Application.APPLICATION_STATUS)


class CSVImportSerializer(serializers.Serializer):
    file = serializers.FileField()

    def validate_file(self, value):
        if not value.name.lower().endswith('.csv'):
            raise serializers.ValidationError('Only .csv files are supported.')
        if value.size == 0:
            raise serializers.ValidationError('Uploaded CSV file is empty.')
        if value.size > 2 * 1024 * 1024:
            raise serializers.ValidationError('CSV file size must not exceed 2 MB.')
        return value
