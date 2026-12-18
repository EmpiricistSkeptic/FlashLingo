from django.contrib.auth import authenticate, get_user_model
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken
from django.db import transaction, IntegrityError
from django.contrib.auth.password_validation import validate_password

from decimal import Decimal


from .models import (
    Category,
    Flashcard,
    UserProgress,
    LanguagePair,
    ListenSession,
    GoogleAccount
)

User = get_user_model()

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "email"]

class GoogleAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = GoogleAccount
        fields = ["id", "user", "google_id"]
        read_only_fields = ["id", "user", "google_id"]

class GoogleAuthRequestSerializer(serializers.Serializer):
    id_token = serializers.CharField(
        required=True,
        allow_blank=False,
        write_only=True,
        max_length=8192,
    )
    nonce = serializers.CharField(
        write_only=True,
        allow_blank=False,
        trim_whitespace=False,
        min_length=20,
        max_length=256,
    )

    def validate_id_token(self, value):
        if not value.strip():
            raise serializers.ValidationError("ID token is required!")
        return value.strip()

class LanguagePairSerializer(serializers.ModelSerializer):
    class Meta:
        model = LanguagePair
        fields = ["id", "native_language", "learning_language", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

class CategorySerializer(serializers.ModelSerializer):
    card_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "language_pair", "card_count", "created_at", "updated_at"]
        read_only_fields = ["id", "card_count", "created_at", "updated_at"]

    def validate_language_pair(self, value):
        request = self.context["request"]
        if value.user_id != request.user.id:
            raise serializers.ValidationError(
                "Language pair does not belong to the current user."
            )
        return value

class FlashcardSerializer(serializers.ModelSerializer):
    transcription = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
    )
    explanation = serializers.DictField(
        required=False,
    )

    class Meta:
        model = Flashcard
        fields = [
            "id",
            "categories",
            "text",
            "translations",
            "examples",
            "transcription",
            "explanation",
            "status",
            "next_review",
            "review_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "categories", "status", "next_review", "review_count", "created_at", "updated_at"]

class UserProgressSerializer(serializers.ModelSerializer):
    flashcard_text = serializers.CharField(source="flashcard.text", read_only=True)
    class Meta:
        model = UserProgress
        fields = [
            "id",
            "flashcard",
            "flashcard_text",
            "result",
            "interval_before",
            "ease_factor_before",
            "status_before",
            "reviewed_at",
        ]
        read_only_fields = fields

class RegisterSerializer(serializers.ModelSerializer):
    username = serializers.CharField(max_length=100)
    password = serializers.CharField(write_only=True, min_length=6)
    email = serializers.EmailField()

    class Meta:
        model = User
        fields = ["email", "password", "username"]

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("This username already exists")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("This email already exists")
        return value
    
    @transaction.atomic
    def create(self, validated_data):
        email = validated_data["email"]
        username = validated_data["username"]

        try:

            with transaction.atomic():
                user = User.objects.create_user(
                    email=email,
                    username=username,
                    password=validated_data["password"],
                    is_active=True
                )
        except IntegrityError as exc:
            if User.objects.filter(email__iexact=email).exists():
                raise serializers.ValidationError({
                    "email": "This email already exists"
                }) from exc

            if User.objects.filter(username=username).exists():
                raise serializers.ValidationError({
                    "username": "This username already exists"
                }) from exc

            raise
        return user

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        user = authenticate(username=data.get("username"), password=data.get("password"))
        if not user:
            raise serializers.ValidationError("Username or password are invalid")
        if not user.is_active:
            raise serializers.ValidationError("Account has not been activated")
                    
        refresh = RefreshToken.for_user(user)
            
        return {
            "user_id": user.pk,
            "refresh": str(refresh),
            "access": str(refresh.access_token),
        }

class TranslationRequestSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=255, trim_whitespace=True)
    language_pair_id = serializers.IntegerField()

    def validate_text(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError("Word cannot be empty.")
        return value

class TranslationResponseSerializer(serializers.Serializer):
    text = serializers.CharField()
    corrected_text = serializers.CharField(
        allow_null=True,
    )
    translations = serializers.ListField(
        child=serializers.CharField(),
    )
    examples = serializers.ListField(
        child=serializers.CharField(),
    )
    transcription = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )
    explanation = serializers.DictField(
        required=False,
        default=dict,
    )

class FlashcardReviewRequestSerializer(serializers.Serializer):
    """Validates the body of POST /api/flashcards/{id}/review/."""
 
    result = serializers.ChoiceField(choices=["again", "hard", "good", "easy"])

class FlashcardStateSerializer(serializers.ModelSerializer):
    """
    Read-only view of a flashcard's scheduling state. Used both for the
    review endpoint's response and for the due-cards endpoint. This is
    deliberately separate from your main FlashcardSerializer (which
    presumably also exposes text/translations/examples/categories) so the
    scheduling endpoints stay lean - add fields here if your frontend needs
    more per-card detail in these two responses specifically.
    """
 
    class Meta:
        model = Flashcard
        fields = [
            "id",
            "text",
            "status",
            "ease_factor",
            "interval",
            "repetitions",
            "learning_step",
            "review_count",
            "next_review",
        ]
        read_only_fields = fields


class TypingEvaluateSerializer(serializers.Serializer):
    flashcard_id = serializers.IntegerField(
        min_value=1,
    )

    answer = serializers.CharField(
        max_length=500,
        allow_blank=False,
    )

    def validate_answer(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Answer cannot be blank."
            )

        return value

class TypingGiveUpSerializer(serializers.Serializer):
    flashcard_id = serializers.IntegerField(
        min_value=1,
    )


class GameGenerateSerializer(serializers.Serializer):
    flashcard_id = serializers.IntegerField(
        min_value=1,
    )


class SentenceEvaluateSerializer(serializers.Serializer):
    flashcard_id = serializers.IntegerField(
        min_value=1,
    )

    context = serializers.CharField(
        max_length=1000,
        allow_blank=False,
    )

    answer = serializers.CharField(
        max_length=1000,
        allow_blank=False,
    )

    def validate_context(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Context cannot be blank."
            )

        return value

    def validate_answer(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Answer cannot be blank."
            )

        return value

class SentenceGiveUpSerializer(serializers.Serializer):
    flashcard_id = serializers.IntegerField(
        min_value=1,
    )
 
    context = serializers.CharField(
        max_length=1000,
        allow_blank=False,
    )
 
    def validate_context(self, value):
        value = value.strip()
 
        if not value:
            raise serializers.ValidationError(
                "Context cannot be blank."
            )
 
        return value

class TranslationEvaluateSerializer(serializers.Serializer):
    flashcard_id = serializers.IntegerField(
        min_value=1,
    )

    source_sentence = serializers.CharField(
        max_length=1000,
        allow_blank=False,
    )

    answer = serializers.CharField(
        max_length=1000,
        allow_blank=False,
    )

    def validate_source_sentence(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Source sentence cannot be blank."
            )

        return value

    def validate_answer(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Answer cannot be blank."
            )

        return value

class TranslationGiveUpSerializer(serializers.Serializer):
    flashcard_id = serializers.IntegerField(
        min_value=1,
    )
 
    source_sentence = serializers.CharField(
        max_length=1000,
        allow_blank=False,
    )
 
    def validate_source_sentence(self, value):
        value = value.strip()
 
        if not value:
            raise serializers.ValidationError(
                "Source sentence cannot be blank."
            )
 
        return value


class GameStatsQuerySerializer(serializers.Serializer):
    """
    Shared by overview/modes/skills — all three only ever need an
    optional language pair scope, nothing else.
    """

    language_pair = serializers.IntegerField(
        min_value=1,
        required=False,
    )


class GameTrendQuerySerializer(serializers.Serializer):
    days = serializers.IntegerField(
        min_value=1,
        max_value=90,
        required=False,
        default=14,
    )

    language_pair = serializers.IntegerField(
        min_value=1,
        required=False,
    )


class GameRecentQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(
        min_value=1,
        max_value=50,
        required=False,
        default=8,
    )

    language_pair = serializers.IntegerField(
        min_value=1,
        required=False,
    )

class ListenSessionSerializer(serializers.ModelSerializer):
    total_cards = serializers.IntegerField(min_value=1, max_value=1000)
    playback_rate = serializers.DecimalField(
        max_digits=3,
        decimal_places=2,
        min_value=Decimal("0.70"),
        max_value=Decimal("1.10"),
        required=False,
        default=Decimal("0.90"),
    )
    language_pair_id = serializers.PrimaryKeyRelatedField(
        source="language_pair",
        queryset=LanguagePair.objects.all(),
    )

    class Meta:
        model = ListenSession
        fields = (
            "id",
            "language_pair_id",
            "status",
            "total_cards",
            "cards_completed",
            "duration_seconds",
            "playback_rate",
            "recall_pause_ms",
            "with_examples",
            "started_at",
            "finished_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "status",
            "cards_completed",
            "duration_seconds",
            "started_at",
            "finished_at",
            "updated_at",
        )

    def validate(self, attrs):
        request = self.context["request"]
        language_pair = attrs["language_pair"]

        if language_pair.user_id != request.user.id:
            raise serializers.ValidationError(
                {"language_pair_id": "Language pair not found."}
            )

        playback_rate = attrs.get(
            "playback_rate",
            Decimal("0.90"),
        )
        allowed_rates = {
            Decimal("0.70"),
            Decimal("0.90"),
            Decimal("1.10"),
        }
        if playback_rate not in allowed_rates:
            raise serializers.ValidationError(
                {"playback_rate": "Unsupported playback speed."}
            )

        return attrs


class FinishListenSessionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=(
            ListenSession.STATUS_COMPLETED,
            ListenSession.STATUS_ABANDONED,
        )
    )
    cards_completed = serializers.IntegerField(
        min_value=0,
        max_value=10000,
    )
    duration_seconds = serializers.IntegerField(
        min_value=0,
        max_value=604800,
    )

    def validate(self, attrs):
        session = self.context["session"]

        if attrs["cards_completed"] > session.total_cards:
            raise serializers.ValidationError(
                {
                    "cards_completed": (
                        "Completed cards cannot exceed total cards."
                    )
                }
            )

        return attrs