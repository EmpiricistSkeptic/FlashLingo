class GoogleAuthServiceError(Exception):
    """Base exception for Google authentication errors."""

class InvalidGoogleToken(GoogleAuthServiceError):
    pass


class GoogleVerificationUnavailable(GoogleAuthServiceError):
    pass


class GoogleEmailNotVerified(GoogleAuthServiceError):
    pass


class GoogleEmailAlreadyRegistered(GoogleAuthServiceError):
    pass


class GoogleAccountAlreadyLinked(GoogleAuthServiceError):
    pass


class GoogleAccountLinkedToAnotherUser(GoogleAuthServiceError):
    pass


class GoogleUserInactive(GoogleAuthServiceError):
    pass


class GoogleAccountCreationConflict(GoogleAuthServiceError):
    pass