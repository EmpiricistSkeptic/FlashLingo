from django.db import models
from django.contrib.auth import get_user_model

from decimal import Decimal

User = get_user_model()

LANGUAGE_CHOICES = [
    ("ru", "Russian"),
    ("en", "English"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("it", "Italian"),
    ("pt", "Portuguese"),
    ("id", "Indonesian"),
    ("ja", "Japanese"),
    ("ko", "Korean"),
    ("zh", "Chinese"),
    ("nl", "Dutch"),
    ("pl", "Polish"),
    ("sv", "Swedish"),
    ("no", "Norwegian"),
    ("da", "Danish"),
    ("fi", "Finnish"),
    ("el", "Greek"),
    ("tr", "Turkish"),
    ("uk", "Ukrainian"),
    ("ro", "Romanian"),
    ("cs", "Czech"),
    ("hu", "Hungarian"),
]

class LanguagePair(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="language_pairs")
    native_language = models.CharField(max_length=10, choices=LANGUAGE_CHOICES)
    learning_language = models.CharField(max_length=10, choices=LANGUAGE_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "native_language", "learning_language"],
                name="unique_language_pair_per_user",
            ),
            models.CheckConstraint(
                condition=~models.Q(native_language=models.F("learning_language")),
                name="different_languages_in_pair",
            )
        ]


class Category(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="categories")
    language_pair = models.ForeignKey(LanguagePair, on_delete=models.CASCADE, related_name="categories")
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["user", "language_pair", "name"],
                name="unique_category_per_user"),
        ]

class Flashcard(models.Model):
    STATUS_CHOICES = (
        ("new", "New"),
        ("learning", "Learning"),
        ("learned", "Learned"),
    )
    
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="flashcards",
    )

    categories = models.ManyToManyField(
        Category,
        related_name="flashcards",
        blank=True,
    )

    text = models.CharField(max_length=255)
    translations = models.JSONField(default=list)
    examples = models.JSONField(default=list)
    transcription = models.CharField(max_length=100, blank=True, default="")
    explanation = models.JSONField(default=dict, blank=True)

    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default="new",
    )

    next_review = models.DateTimeField(null=True, blank=True)
    ease_factor = models.FloatField(default=2.5)
    interval = models.FloatField(default=0.0)  
    repetitions = models.PositiveIntegerField(default=0)
    learning_step = models.PositiveSmallIntegerField(default=0)
    review_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

class UserProgress(models.Model):
    RESULT_CHOICES = [
        ("again", "Again"),
        ("hard", "Hard"),
        ("good", "Good"),
        ("easy", "Easy")
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="progress")
    flashcard = models.ForeignKey(Flashcard, on_delete=models.CASCADE, related_name="progress")
    result = models.CharField(max_length=10, choices=RESULT_CHOICES)
    interval_before = models.FloatField()
    ease_factor_before = models.FloatField()
    status_before = models.CharField(max_length=12)
    
    reviewed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.flashcard.text} - {self.result}"

class GameAttempt(models.Model):
    GAME_TYPE_CHOICES = (
        ("typing", "Typing"),
        ("sentence", "Sentence"),
        ("translation", "Translation"),
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="game_attempts",
    )

    flashcard = models.ForeignKey(
        Flashcard,
        on_delete=models.CASCADE,
        related_name="game_attempts",
    )

    game_type = models.CharField(
        max_length=12,
        choices=GAME_TYPE_CHOICES,
    )

    is_correct = models.BooleanField()

    user_answer = models.TextField(
        max_length=1000,
    )

    gave_up = models.BooleanField(
        default=False,
    )

    # Typing: None.
    # AI games: 0.0 - 1.0.
    score = models.FloatField(
        null=True,
        blank=True,
    )

    feedback = models.TextField(
        blank=True,
        default="", 
    )

    explanation = models.TextField(
        blank=True, 
        default="",
    )

    correction = models.TextField(
        blank=True, 
        default="", 
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=[
                    "user",
                    "flashcard",
                    "game_type",
                ]
            ),
        ]

    def __str__(self):
        return (
            f"{self.user.username} - "
            f"{self.game_type} - "
            f"{self.flashcard.text} - "
            f"{self.is_correct}"
        )

class ListenSession(models.Model):
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_COMPLETED = "completed"
    STATUS_ABANDONED = "abandoned"

    STATUS_CHOICES = (
        (STATUS_IN_PROGRESS, "In progress"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_ABANDONED, "Abandoned"),
    )

    PLAYBACK_RATE_CHOICES = (
        (Decimal("0.70"), "Slow"),
        (Decimal("0.90"), "Normal"),
        (Decimal("1.10"), "Fast"),
    )

    RECALL_PAUSE_CHOICES = (
        (2000, "2 seconds"),
        (4000, "4 seconds"),
        (6000, "6 seconds"),
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="listen_sessions",
    )

    language_pair = models.ForeignKey(
        LanguagePair,
        on_delete=models.CASCADE,
        related_name="listen_sessions",
    )

    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default=STATUS_IN_PROGRESS,
    )

    total_cards = models.PositiveIntegerField()
    cards_completed = models.PositiveIntegerField(default=0)
    duration_seconds = models.PositiveIntegerField(default=0)

    playback_rate = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        choices=PLAYBACK_RATE_CHOICES,
        default=Decimal("0.90"),
    )

    recall_pause_ms = models.PositiveSmallIntegerField(
        choices=RECALL_PAUSE_CHOICES,
        default=4000,
    )

    with_examples = models.BooleanField(default=True)

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-started_at",)
        indexes = [
            models.Index(
                fields=["user", "started_at"],
                name="listen_user_started_idx",
            ),
            models.Index(
                fields=["user", "language_pair", "started_at"],
                name="listen_pair_started_idx",
            ),
            models.Index(
                fields=["status", "updated_at"],
                name="listen_status_updated_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_cards__gte=1),
                name="listen_total_cards_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    cards_completed__lte=models.F("total_cards")
                ),
                name="listen_completed_lte_total",
            ),
        ]

    def __str__(self):
        return (
            f"{self.user.username} - Listen Mode - "
            f"{self.status} ({self.cards_completed}/{self.total_cards})"
        )

class GoogleAccount(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="google_account")
    google_id = models.CharField(
        max_length=255,
        unique=True,
        null=True,
        blank=True,
        default=None,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Google account: {self.user.username}"