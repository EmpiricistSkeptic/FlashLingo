import hashlib
import hmac
import logging
import secrets

import cachecontrol

import requests as http_requests

from django.conf import settings
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.utils.text import slugify

from google.auth import exceptions as google_auth_exceptions
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from ...models import GoogleAccount
from ...exceptions import (
    InvalidGoogleToken,
    GoogleVerificationUnavailable,
    GoogleEmailNotVerified,
    GoogleEmailAlreadyRegistered,
    GoogleAccountAlreadyLinked,
    GoogleAccountLinkedToAnotherUser,
    GoogleUserInactive,
    GoogleAccountCreationConflict,
)

logger = logging.getLogger(__name__)

# ============================================================
# GOOGLE HTTP SESSION
# ============================================================

class _TimeoutSession(http_requests.Session):
    """Requests session with a limited connection/read timeout."""

    def request(self, *args, **kwargs):
        kwargs["timeout"] = (3.05, 8)
        return super().request(*args, **kwargs)

# CacheControl uses an in-memory, thread-safe DictCache by default.
# The cache is shared within this Django process and resets on restart.
_GOOGLE_SESSION = cachecontrol.CacheControl(
    _TimeoutSession()
)

_GOOGLE_REQUEST = google_requests.Request(
    session=_GOOGLE_SESSION
)

class GoogleAuthService:
    """Service for Google authentication and account linking."""

    @staticmethod
    def verify_google_token(token, nonce):
        """
        Verify Google ID token and validate its nonce.
        """

        if (
            not isinstance(token, str)
            or not token
            or len(token) > 8192
        ):
            raise InvalidGoogleToken()

        if (
            not isinstance(nonce, str)
            or not 20 <= len(nonce) <= 256
        ):
            raise InvalidGoogleToken()

        expected_nonce = hashlib.sha256(nonce.encode("utf-8")).hexdigest()

        client_id = getattr(
            settings,
            "GOOGLE_OAUTH2_CLIENT_ID",
            None,
        )

        if not isinstance(client_id, str) or not client_id.strip():
            logger.error("GOOGLE_OAUTH2_CLIENT_ID is not configured.")
            raise GoogleVerificationUnavailable()

        try:
            google_data = id_token.verify_oauth2_token(
                token,
                _GOOGLE_REQUEST,
                client_id,
                clock_skew_in_seconds=10,
            )
        except google_auth_exceptions.TransportError as exc:
            logger.exception("Google token verification transport error.")
            raise GoogleVerificationUnavailable() from exc

        except (
            ValueError,
            google_auth_exceptions.GoogleAuthError,
        ) as exc:
            logger.warning(
                "Google ID token verification failed: %s: %s",
                type(exc).__name__,
                str(exc)[:200],
            )
            raise InvalidGoogleToken() from exc

        except Exception as exc:
            logger.exception("Unexpected Google token verification error.")
            raise GoogleVerificationUnavailable() from exc

        token_nonce = google_data.get("nonce")

        if not isinstance(token_nonce, str):
            raise InvalidGoogleToken()

        if not hmac.compare_digest(
            token_nonce.encode("utf-8"),
            expected_nonce.encode("ascii"),
        ):
            logger.warning("Google ID token nonce validation failed.")
            raise InvalidGoogleToken()

        google_id = google_data.get("sub")

        if (
            not isinstance(google_id, str)
            or not google_id
            or len(google_id) > 255
        ):
            raise InvalidGoogleToken()

        return google_data

    @staticmethod
    def _get_verified_email(google_data):
        """
        Return verified Google email or reject registration.
        """

        email = google_data.get("email")
        if (
            not isinstance(email, str)
            or not email.strip()
            or google_data.get("email_verified") is not True
        ):
            raise GoogleEmailNotVerified()

        return email.strip().lower()

    @staticmethod
    def _create_user_with_unique_username(
        email,
        first_name,
        last_name,
    ):
        """
        Create a user with a unique username.
    
        Retry with a random suffix if another request claims
        the same username concurrently.
        """

        base_username = (
            slugify(email.split("@", 1)[0])[:140]
            or "google-user"
        )

        for attempt in range(5):
            suffix = (
                ""
                if attempt == 0
                else f"-{secrets.token_hex(3)}"
            )
            username = (
                f"{base_username[:150 - len(suffix)]}{suffix}"
            )
            try:
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=username,
                        email=email,
                        password=None,
                        first_name=first_name,
                        last_name=last_name,
                    )
                return user
            except IntegrityError:
                # Only retry when the actual username is occupied.
                if User.objects.filter(username=username).exists():
                    continue
            
                raise
            
        raise GoogleAccountCreationConflict()

    @staticmethod
    def authenticate_or_register_google_user(google_data):
        """
        Authenticate an existing Google-linked user or create a new one.
    
        Existing accounts are identified exclusively by Google sub.
        Email is used only to prevent accidental duplicate registration.
        """

        google_id = google_data.get("sub")

        if not google_id:
            raise InvalidGoogleToken()

        google_acc = (
            GoogleAccount.objects
            .select_related("user")
            .filter(google_id=google_id)
            .first()
        )

        if google_acc:
            if not google_acc.user.is_active:
                raise GoogleUserInactive()
            return google_acc.user, False

        # A new account requires a verified Google email.
        email = GoogleAuthService._get_verified_email(google_data)

        first_name = google_data.get("given_name", "") or ""
        last_name = google_data.get("family_name", "") or ""

        if not isinstance(first_name, str):
            first_name = ""

        if not isinstance(last_name, str):
            last_name = ""

        try:
            with transaction.atomic():
                google_acc = (
                    GoogleAccount.objects
                    .select_related("user")
                    .filter(google_id=google_id)
                    .first()
                )

                if google_acc:
                    if not google_acc.user.is_active:
                        raise GoogleUserInactive()
                    return google_acc.user, False

                # Never automatically attach Google to an existing account.
                if User.objects.filter(email__iexact=email).exists():
                    raise GoogleEmailAlreadyRegistered()

                user = (
                    GoogleAuthService._create_user_with_unique_username(
                        email,
                        first_name,
                        last_name,
                    )
                )

                google_acc = GoogleAccount.objects.create(
                    user=user,
                    google_id=google_id,
                )
                return user, True
        except IntegrityError as exc:
            # Another request may have registered the same Google sub.
            google_acc = (
                GoogleAccount.objects
                .select_related("user")
                .filter(google_id=google_id)
                .first()
            )
        
            if google_acc:
                if not google_acc.user.is_active:
                    raise GoogleUserInactive()
        
                return google_acc.user, False
            
             # Also handle a concurrent email registration if a DB
             # uniqueness constraint is present.
            if User.objects.filter(email__iexact=email).exists():
                raise GoogleEmailAlreadyRegistered() from exc
            
            logger.exception("Google account creation database conflict.")
            raise GoogleAccountCreationConflict() from exc

    @staticmethod
    def link_google_account(user, google_data):
        """
        Link Google identity to an already authenticated Django user.
        """

        google_id = google_data.get("sub")

        if not google_id:
            raise InvalidGoogleToken()

        if not user.is_active:
            raise GoogleUserInactive()

        try:
            with transaction.atomic():
                google_acc, _ = (
                    GoogleAccount.objects
                    .select_for_update()
                    .get_or_create(user=user)
                )

                # Linking the same Google account again is harmless.
                if google_acc.google_id == google_id:
                    return google_acc

                # One Django user can have only one linked Google account.
                if google_acc.google_id:
                    raise GoogleAccountAlreadyLinked()

                # One Google identity can belong to only one Django user.
                already_linked = (
                    GoogleAccount.objects
                    .filter(google_id=google_id)
                    .exclude(user=user)
                    .exists()
                )
                if already_linked:
                    raise GoogleAccountLinkedToAnotherUser()

                google_acc.google_id = google_id
                google_acc.save(
                    update_fields=["google_id"]
                )
                return google_acc
        except IntegrityError as exc:
            # Only classify the error as a Google identity conflict
            # if this identity was actually linked to another user.
            already_linked = (
                GoogleAccount.objects
                .filter(google_id=google_id)
                .exclude(user=user)
                .exists()
            )
        
            if already_linked:
                raise GoogleAccountLinkedToAnotherUser() from exc
        
            logger.exception(
                "Unexpected database error while linking Google account."
            )
            raise

                


        