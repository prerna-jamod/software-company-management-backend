
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.tokens import AccessToken

from employees.models import Employees


@database_sync_to_async
def get_employee_from_token(token):
    try:
        access_token = AccessToken(token)

        user_id = access_token.get("user_id")

        if not user_id:
            return None, None

        User = get_user_model()
        user = User.objects.filter(pk=user_id).first()

        if not user or not user.is_active:
            return None, None

        employee = Employees.objects.filter(
            email__iexact=user.email
        ).first()

        if not employee:
            return None, None

        return user, employee

    except Exception:
        return None, None


class JWTAuthMiddleware:

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):

        query_string = scope.get("query_string", b"").decode()

        query_params = parse_qs(query_string)

        token = query_params.get("token", [None])[0]

        scope["user"] = AnonymousUser()
        scope["employee"] = None

        if token:
            user, employee = await get_employee_from_token(token)

            if user and employee:
                scope["user"] = user
                scope["employee"] = employee

        return await self.inner(scope, receive, send)


def JWTAuthMiddlewareStack(inner):
    return JWTAuthMiddleware(inner)
