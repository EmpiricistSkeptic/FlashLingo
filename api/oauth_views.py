
from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import UserRateThrottle, AnonRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.authentication import JWTAuthentication
from django.contrib.auth.models import update_last_login

from .serializers import GoogleAuthRequestSerializer, UserSerializer
from .models import GoogleAccount
from .throttles import AuthThrottle


from api.services.googleOAuth.google_auth import GoogleAuthService

from .exceptions import (
    InvalidGoogleToken,
    GoogleVerificationUnavailable,
    GoogleEmailNotVerified,
    GoogleEmailAlreadyRegistered,
    GoogleAccountAlreadyLinked,
    GoogleAccountLinkedToAnotherUser,
    GoogleUserInactive,
    GoogleAccountCreationConflict,
)

class AuthViewSet(viewsets.GenericViewSet):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = GoogleAuthRequestSerializer

    def get_throttles(self):
        if self.action in [
            "google_auth",
            "google_link",
        ]:
            return [AuthThrottle()]
        return [AnonRateThrottle()]

    @staticmethod
    def get_tokens_for_user(user):
        refresh = RefreshToken.for_user(user)
        tokens = {
            "refresh": str(refresh),
            "access": str(refresh.access_token),
        }
        update_last_login(None, user)
        return tokens

    @action(detail=False, methods=["post"], url_path="google")
    def google_auth(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        id_token_value = serializer.validated_data["id_token"]
        nonce_value = serializer.validated_data["nonce"]

        try:
            google_data = GoogleAuthService.verify_google_token(
                id_token_value,
                nonce_value,
            )
            user, created = (
                GoogleAuthService.authenticate_or_register_google_user(
                    google_data
                )
            )
        except InvalidGoogleToken:
            return Response(
                {
                    "code": "invalid_google_token",
                    "error": "Invalid Google ID token",
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )
        
        except GoogleVerificationUnavailable:
            return Response(
                {"error": "Google verification is temporarily unavailable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        
        except GoogleEmailNotVerified:
            return Response(
                {"error": "Google email is missing or not verified"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        
        except GoogleEmailAlreadyRegistered:
            return Response(
                {
                    "error": "account_already_exists",
                    "message": (
                        "An account with this email already exists. "
                        "Sign in using your existing account and connect "
                        "Google from account settings."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )
        
        except GoogleUserInactive:
            return Response(
                {"error": "This account is inactive"},
                status=status.HTTP_403_FORBIDDEN,
            )
        
        except GoogleAccountCreationConflict:
            return Response(
                {"error": "Unable to create Google account"},
                status=status.HTTP_409_CONFLICT,
            )

        tokens = self.get_tokens_for_user(user)

        return Response({
            "user": UserSerializer(
                user,
                context=self.get_serializer_context(),
            ).data,
            "tokens": tokens,
            "message": (
                "Registration successful" if created
                else "Authentication successful"
            ),
        },
        status=(
            status.HTTP_201_CREATED if created
            else status.HTTP_200_OK
        ),
    )

    @action(
        detail=False,
        methods=["post"],
        url_path="google/link",
        permission_classes=[IsAuthenticated],
        authentication_classes=[JWTAuthentication]
    )
    def google_link(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        id_token_value = serializer.validated_data["id_token"]
        nonce_value = serializer.validated_data["nonce"]

        try:
            google_data = GoogleAuthService.verify_google_token(
                id_token_value,
                nonce_value,
            )
            GoogleAuthService.link_google_account(
                request.user,
                google_data,
            )
        except InvalidGoogleToken:
            return Response(
                {
                    "code": "invalid_google_token",
                    "error": "Invalid Google ID token",
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )
        
        except GoogleVerificationUnavailable:
            return Response(
                {"error": "Google verification is temporarily unavailable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        
        except GoogleAccountAlreadyLinked:
            return Response(
                {"error": "Another Google account is already linked"},
                status=status.HTTP_409_CONFLICT,
            )
        
        except GoogleAccountLinkedToAnotherUser:
            return Response(
                {"error": "This Google account is linked to another user"},
                status=status.HTTP_409_CONFLICT,
            )
        
        except GoogleUserInactive:
            return Response(
                {"error": "This account is inactive"},
                status=status.HTTP_403_FORBIDDEN,
            )
        
        return Response(
            {
                "message": "Google account linked successfully",
                "user": UserSerializer(
                    request.user,
                    context=self.get_serializer_context(),
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="google/status",
        permission_classes=[IsAuthenticated],
        authentication_classes=[JWTAuthentication],
    )
    def google_status(self, request):
        connected = GoogleAccount.objects.filter(
            user=request.user,
            google_id__isnull=False,
        ).exclude(google_id="").exists()

        return Response(
            {"connected": connected},
            status=status.HTTP_200_OK,
        )