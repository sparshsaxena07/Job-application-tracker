from rest_framework.permissions import BasePermission


class IsOwner(BasePermission):
    """Object-level permission ensuring users can only access their own records."""

    def has_object_permission(self, request, view, obj):
        return obj.user_id == request.user.id
