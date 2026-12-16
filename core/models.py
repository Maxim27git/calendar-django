from django.db import models

from .constants import TOPIC_LABELS, WEEKDAYS
from .fun_content import TAROT_BY_KEY
from .utils import calculate_age, zodiac_sign


class Profile(models.Model):
    """Профиль единственного пользователя (приложение однопользовательское, без авторизации)."""

    name = models.CharField("Имя", max_length=100, blank=True)
    birth_date = models.DateField("Дата рождения", null=True, blank=True)
    interests = models.JSONField("Интересы", default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Профиль"
        verbose_name_plural = "Профиль"

    def __str__(self):
        return self.name or "Профиль"

    @classmethod
    def get_solo(cls) -> "Profile":
        profile, _ = cls.objects.get_or_create(pk=1)
        return profile

    @property
    def age(self):
        return calculate_age(self.birth_date) if self.birth_date else None

    @property
    def zodiac(self):
        return zodiac_sign(self.birth_date) if self.birth_date else None

    @property
    def interest_labels(self):
        return [TOPIC_LABELS[t] for t in self.interests if t in TOPIC_LABELS]


class Habit(models.Model):
    title = models.CharField("Название", max_length=100)
    color = models.CharField("Цвет", max_length=7, default="#4f7cff")
    # Список дней недели (0=Пн … 6=Вс). Пустой список = каждый день.
    schedule = models.JSONField("Расписание", default=list, blank=True)
    archived = models.BooleanField("В архиве", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Привычка"
        verbose_name_plural = "Привычки"
        ordering = ["created_at"]

    def __str__(self):
        return self.title

    def is_scheduled_on(self, day) -> bool:
        return not self.schedule or day.weekday() in self.schedule

    @property
    def contrast_color(self) -> str:
        """Цвет текста/галочки поверх заливки цветом привычки: тёмный на светлых
        цветах, белый на тёмных (по относительной яркости WCAG)."""
        try:
            r, g, b = (int(self.color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        except (ValueError, TypeError):
            return "#ffffff"

        def channel(c):
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        luminance = 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
        # Порог ~0.179 — точка, где контраст с белым и с чёрным одинаков
        return "#1d2433" if luminance > 0.179 else "#ffffff"

    @property
    def schedule_display(self) -> str:
        if not self.schedule:
            return "Каждый день"
        names = dict(WEEKDAYS)
        return ", ".join(names[d] for d in sorted(self.schedule) if d in names)


class HabitLog(models.Model):
    """Отметка выполнения привычки за конкретный день."""

    habit = models.ForeignKey(Habit, on_delete=models.CASCADE, related_name="logs")
    date = models.DateField("Дата")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Отметка привычки"
        verbose_name_plural = "Отметки привычек"
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["habit", "date"], name="unique_habit_log_per_day"),
        ]

    def __str__(self):
        return f"{self.habit} — {self.date:%d.%m.%Y}"


class TarotDraw(models.Model):
    """Вытянутая карта Таро. Одна карта на дату для пользователя (профиля)."""

    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="tarot_draws")
    date = models.DateField("Дата")
    card = models.CharField("Карта", max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Карта Таро"
        verbose_name_plural = "Карты Таро"
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["profile", "date"], name="unique_tarot_per_day"),
        ]

    def __str__(self):
        return f"{self.date:%d.%m.%Y}: {self.card}"

    @property
    def card_info(self):
        return TAROT_BY_KEY.get(self.card)


class DiceRoll(models.Model):
    """Бросок кубика. Ограничений нет — каждый бросок пишется в историю."""

    date = models.DateField("День")
    value = models.PositiveSmallIntegerField("Значение")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Бросок кубика"
        verbose_name_plural = "Броски кубика"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(value__gte=1, value__lte=6), name="dice_value_1_6"
            ),
        ]

    def __str__(self):
        return f"{self.date:%d.%m.%Y}: {self.value}"

    @property
    def face(self) -> str:
        return "⚀⚁⚂⚃⚄⚅"[self.value - 1]
