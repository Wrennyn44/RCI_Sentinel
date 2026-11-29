# core/utils.py
from .models import AuditLog


def create_audit_log(
    request,
    action,
    model_name,
    object_id,
    changes=None
):
    AuditLog.objects.create(
        user=request.user if request.user.is_authenticated else None,
        action=action,
        model_name=model_name,
        object_id=str(object_id),
        changes=changes or {},
        ip_address=get_client_ip(request)
    )


def get_client_ip(request):
    return request.META.get("REMOTE_ADDR")