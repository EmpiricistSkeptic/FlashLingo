from rest_framework.throttling import UserRateThrottle
from rest_framework.throttling import (
    ScopedRateThrottle,
)
from rest_framework.throttling import SimpleRateThrottle

class TranslationThrottle(UserRateThrottle):
    scope = "translation"

class AuthThrottle(SimpleRateThrottle):
    scope = "auth"

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = f"user-{request.user.pk}"
        else:
            ident = f"ip-{self.get_ident(request)}"

        return self.cache_format % {
            "scope": self.scope,
            "ident": ident,
        }

class AIGameThrottle(
    ScopedRateThrottle
):
    pass

