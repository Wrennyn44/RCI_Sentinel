from django.urls import path

from .api import AdminCheckView, MeView, UserSubjectView


urlpatterns = [
    path("me/", MeView.as_view(), name="supabase_me"),
    path("admin-check/", AdminCheckView.as_view(), name="supabase_admin_check"),
    path("users/<str:subject>/", UserSubjectView.as_view(), name="supabase_user_subject"),
]
