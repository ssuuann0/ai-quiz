import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Attempt(models.Model):
    class Mode(models.TextChoices):
        SINGLE = "single_choice", "Один ответ"
        MULTIPLE = "multiple_choice", "Несколько ответов"
        OPEN = "open", "Открытый ответ"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attempts"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)
    lecture = models.TextField()
    mode = models.CharField(max_length=20, choices=Mode.choices)
    requested = models.PositiveSmallIntegerField()
    expanded = models.BooleanField(default=False)
    questions = models.JSONField()
    answers = models.JSONField(default=dict)
    reviews = models.JSONField(default=dict)
    points = models.DecimalField(max_digits=4, decimal_places=1, null=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["owner", "-created_at"])]

    @property
    def next_number(self):
        return next((i for i in range(1, self.requested + 1) if str(i) not in self.answers), 1)

    @property
    def percent(self):
        if self.points is not None:
            return round(100 * self.points / self.requested, 1)

    def as_quiz(self):
        return dict(
            id=str(self.pk),
            type=self.mode,
            requested=self.requested,
            lecture=self.lecture,
            questions=self.questions,
            answers=self.answers,
            reviews=self.reviews,
            finished=self.finished_at is not None,
        )

    def finish(self, points):
        self.finished_at = timezone.now()
        self.points = points
        self.save(update_fields=["finished_at", "points"])
