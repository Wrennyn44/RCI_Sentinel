from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView


class IsSupabaseAdmin(BasePermission):
    message = "Administrator access is required."

    def has_permission(self, request, view):
        claims = getattr(request, "auth", {}) or {}
        app_metadata = claims.get("app_metadata") or {}
        return app_metadata.get("role") == "admin"


class SupabaseSubjectPermission(BasePermission):
    message = "You cannot access another Supabase user's resources."

    def has_permission(self, request, view):
        subject = view.kwargs.get("subject")
        return bool(subject and subject == getattr(request, "supabase_user_id", None))


class MeView(APIView):
    def get(self, request):
        claims = request.auth or {}
        return Response({
            "supabase_user_id": request.supabase_user_id,
            "role": claims.get("role"),
            "email": claims.get("email"),
        })


class AdminCheckView(APIView):
    permission_classes = [IsSupabaseAdmin]

    def get(self, request):
        return Response({"detail": "Administrator access granted."})


class UserSubjectView(APIView):
    permission_classes = [SupabaseSubjectPermission]

    def get(self, request, subject):
        return Response({"supabase_user_id": subject})
