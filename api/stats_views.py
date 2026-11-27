from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status, viewsets

from .serializers import UserProgressSerializer

from api.services import stats_service
from .models import UserProgress, ListenSession

from django.db.models import Avg, Count, Q, Sum

def _parse_int_query_param(request, name):
    """
    None if the param is absent; the int value if present and valid;
    raises ValidationError (→ clean 400, not a 500) if present but not a
    valid integer.
    """
    raw = request.query_params.get(name)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise ValidationError({name: f"'{raw}' is not a valid integer."})

class ProgressViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only by design — UserProgress rows are only ever created by
    FlashcardViewSet.review(), never directly by the user.
    """
    permission_classes = [IsAuthenticated]
    serializer_class = UserProgressSerializer

    def get_queryset(self):
        qs = UserProgress.objects.filter(user=self.request.user).order_by("-reviewed_at")

        flashcard_id = self.request.query_params.get("flashcard")
        if flashcard_id is not None:
            qs = qs.filter(flashcard_id=flashcard_id)

        limit = _parse_int_query_param(self.request, "limit")
        if limit is not None:
            qs = qs[: max(1, min(limit, 200))]

        return qs


class StatsOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        language_pair_id = _parse_int_query_param(request, "language_pair")
        return Response(stats_service.get_overview(request.user, language_pair_id))


class LanguageStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(stats_service.get_language_comparison(request.user))


class CategoryStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        language_pair_id = _parse_int_query_param(request, "language_pair")
        if language_pair_id is None:
            return Response(
                {"detail": "language_pair is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(stats_service.get_category_comparison(request.user, language_pair_id))


class DifficultCardsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        language_pair_id = _parse_int_query_param(request, "language_pair")
        category_id = _parse_int_query_param(request, "category")
        limit = _parse_int_query_param(request, "limit") or 10
        return Response(
            stats_service.get_difficult_cards(request.user, language_pair_id, category_id, limit)
        )


class AccuracyTrendView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        language_pair_id = _parse_int_query_param(request, "language_pair")
        days = _parse_int_query_param(request, "days") or 7
        days = max(1, min(days, 90))
        return Response(stats_service.get_accuracy_trend(request.user, language_pair_id, days))

class ListenSessionStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = ListenSession.objects.filter(user=request.user)

        raw_language_pair_id = request.query_params.get("language_pair_id")
        if raw_language_pair_id is not None:
            try:
                language_pair_id = int(raw_language_pair_id)
            except (TypeError, ValueError):
                raise ValidationError(
                    {"language_pair_id": "A valid integer is required."}
                )

            queryset = queryset.filter(language_pair_id=language_pair_id)

        aggregates = queryset.aggregate(
            total_sessions=Count("id"),
            completed_sessions=Count(
                "id", filter=Q(status="completed")
            ),
            abandoned_sessions=Count(
                "id", filter=Q(status="abandoned")
            ),
            in_progress_sessions=Count(
                "id", filter=Q(status="in_progress")
            ),
            total_cards_completed=Sum("cards_completed"),
            total_duration_seconds=Sum("duration_seconds"),
            average_duration_seconds=Avg(
                "duration_seconds",
                filter=Q(status__in=["completed", "abandoned"]),
            ),
        )

        recent_sessions = queryset.order_by("-started_at")[:8]

        return Response(
            {
                "total_sessions": aggregates["total_sessions"] or 0,
                "completed_sessions": aggregates["completed_sessions"] or 0,
                "abandoned_sessions": aggregates["abandoned_sessions"] or 0,
                "in_progress_sessions": aggregates["in_progress_sessions"] or 0,
                "total_cards_completed": aggregates["total_cards_completed"] or 0,
                "total_duration_seconds": aggregates["total_duration_seconds"] or 0,
                "average_duration_seconds": round(
                    aggregates["average_duration_seconds"] or 0
                ),
                "recent_sessions": [
                    {
                        "id": session.id,
                        "status": session.status,
                        "total_cards": session.total_cards,
                        "cards_completed": session.cards_completed,
                        "duration_seconds": session.duration_seconds,
                        "playback_rate": str(session.playback_rate),
                        "recall_pause_ms": session.recall_pause_ms,
                        "with_examples": session.with_examples,
                        "started_at": (
                            session.started_at.isoformat()
                            if session.started_at
                            else None
                        ),
                        "finished_at": (
                            session.finished_at.isoformat()
                            if session.finished_at
                            else None
                        ),
                    }
                    for session in recent_sessions
                ],
            }
        )