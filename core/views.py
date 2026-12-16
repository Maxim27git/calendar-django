import secrets
from collections import Counter, defaultdict
from datetime import timedelta

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST

from . import news, utils
from .constants import WEEKDAYS
from .forms import HABIT_COLORS, HabitForm, ProfileForm
from .fun_content import TAROT_DECK
from .models import DiceRoll, Habit, HabitLog, Profile, TarotDraw

HISTORY_DAYS = 14
DICE_HISTORY_LIMIT = 10


def profile(request):
    profile_obj = Profile.get_solo()
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=profile_obj)
        if form.is_valid():
            form.save()
            messages.success(request, "Профиль сохранён.")
            return redirect("core:profile")
    else:
        form = ProfileForm(instance=profile_obj)
    return render(request, "core/profile.html", {"form": form, "profile": profile_obj})


# ---------------------------------------------------------------------------
# Календарь и привычки
# ---------------------------------------------------------------------------

def calendar_url(day) -> str:
    return f"{reverse('core:calendar')}?date={day.isoformat()}"


def _calendar_context(selected, habit_form=None):
    today = utils.today()
    weeks = utils.month_grid(selected.year, selected.month)
    grid_start, grid_end = weeks[0][0], weeks[-1][-1]

    active = list(Habit.objects.filter(archived=False))
    archived = list(Habit.objects.filter(archived=True))

    # Отметки активных привычек: для точек в сетке месяца и истории за HISTORY_DAYS дней.
    history_start = selected - timedelta(days=HISTORY_DAYS - 1)
    logs = HabitLog.objects.filter(habit__archived=False).values_list("habit_id", "date")
    done_by_habit = defaultdict(set)
    for habit_id, d in logs:
        done_by_habit[habit_id].add(d)

    month_counts = Counter(
        d for dates in done_by_habit.values() for d in dates if grid_start <= d <= grid_end
    )

    habit_rows = []
    for habit in active:
        done = done_by_habit[habit.id]
        habit_rows.append({
            "habit": habit,
            "done": selected in done,
            "scheduled": habit.is_scheduled_on(selected),
            "streak": utils.current_streak(done, habit.schedule, selected),
            "total": len(done),
            "history": [
                {
                    "date": history_start + timedelta(days=i),
                    "done": (history_start + timedelta(days=i)) in done,
                    "scheduled": habit.is_scheduled_on(history_start + timedelta(days=i)),
                }
                for i in range(HISTORY_DAYS)
            ],
        })
    # Сначала запланированные на выбранный день
    habit_rows.sort(key=lambda r: not r["scheduled"])

    scheduled_rows = [r for r in habit_rows if r["scheduled"]]
    return {
        "selected": selected,
        "today": today,
        "is_future": selected > today,
        "weeks": [
            [
                {
                    "date": d,
                    "in_month": d.month == selected.month,
                    "count": month_counts.get(d, 0),
                    "url": calendar_url(d),
                }
                for d in week
            ]
            for week in weeks
        ],
        "prev_month_url": calendar_url(utils.shift_month(selected, -1)),
        "next_month_url": calendar_url(utils.shift_month(selected, 1)),
        "prev_day_url": calendar_url(selected - timedelta(days=1)),
        "next_day_url": calendar_url(selected + timedelta(days=1)),
        "today_url": calendar_url(today),
        "habit_rows": habit_rows,
        "done_count": sum(r["done"] for r in scheduled_rows),
        "scheduled_count": len(scheduled_rows),
        "archived": archived,
        "habit_form": habit_form or HabitForm(initial={"color": HABIT_COLORS[len(active) % len(HABIT_COLORS)]}),
        "history_days": HISTORY_DAYS,
        "weekdays": WEEKDAYS,
    }


def _selected_from_get(request):
    """День из ``?date=``; пусто или ошибка → сегодня (с сообщением при ошибке)."""
    raw = request.GET.get("date")
    selected = utils.parse_date_param(raw, default=None)
    if selected is None:
        if raw:
            messages.error(request, "Некорректная дата в адресе — показан сегодняшний день.")
        selected = utils.today()
    return selected


def calendar_view(request):
    return render(request, "core/calendar.html", _calendar_context(_selected_from_get(request)))


def _selected_from_post(request):
    return utils.parse_date_param(request.POST.get("date"), default=utils.today())


@require_POST
def habit_create(request):
    selected = _selected_from_post(request)
    form = HabitForm(request.POST)
    if form.is_valid():
        habit = form.save()
        messages.success(request, f"Привычка «{habit.title}» добавлена.")
        return redirect(calendar_url(selected))
    return render(request, "core/calendar.html", _calendar_context(selected, habit_form=form), status=400)


@require_POST
def habit_toggle(request, pk):
    """Ставит или снимает отметку привычки за день из POST-поля ``date``."""
    habit = get_object_or_404(Habit, pk=pk)
    day = utils.parse_date_param(request.POST.get("date"))
    if day is None:
        messages.error(request, "Не удалось определить день отметки.")
        return redirect("core:calendar")
    if habit.archived:
        messages.error(request, "Привычка в архиве — сначала восстановите её.")
    elif day > utils.today():
        messages.error(request, "Нельзя отметить привычку за будущий день.")
    else:
        log, created = HabitLog.objects.get_or_create(habit=habit, date=day)
        if not created:
            log.delete()
    return redirect(calendar_url(day))


@require_POST
def habit_archive(request, pk):
    habit = get_object_or_404(Habit, pk=pk)
    habit.archived = not habit.archived
    habit.save(update_fields=["archived"])
    if habit.archived:
        messages.success(request, f"«{habit.title}» перенесена в архив. История сохранена.")
    else:
        messages.success(request, f"«{habit.title}» восстановлена.")
    return redirect(calendar_url(_selected_from_post(request)))


# ---------------------------------------------------------------------------
# Развлечения: гороскоп, установка дня, Таро, кубик
# ---------------------------------------------------------------------------
# Правила повторного получения результата:
# - гороскоп и установка детерминированы от даты (и знака) — всегда одинаковы;
# - Таро: одна карта на дату, повторное «вытянуть» возвращает ту же карту;
# - кубик: без ограничений, каждый бросок сохраняется в историю;
# - для будущих дней карту и бросок получить нельзя — только посмотреть
#   гороскоп и установку.

REVEAL_SESSION_KEY = "fun_reveal"


def _random_card_key() -> str:
    return secrets.choice(TAROT_DECK)["key"]


def _roll_die() -> int:
    return secrets.randbelow(6) + 1


def fun_url(day) -> str:
    return f"{reverse('core:fun')}?date={day.isoformat()}"


def fun_view(request):
    selected = _selected_from_get(request)
    today = utils.today()
    profile_obj = Profile.get_solo()
    zodiac = profile_obj.zodiac
    tarot = TarotDraw.objects.filter(profile=profile_obj, date=selected).first()
    day_rolls = DiceRoll.objects.filter(date=selected)
    # Анимация переворота/броска — только сразу после действия, не при каждом открытии
    reveal = request.session.pop(REVEAL_SESSION_KEY, None)

    context = {
        "selected": selected,
        "today": today,
        "is_future": selected > today,
        "prev_day_url": fun_url(selected - timedelta(days=1)),
        "next_day_url": fun_url(selected + timedelta(days=1)),
        "today_url": fun_url(today),
        "profile": profile_obj,
        "zodiac": zodiac,
        "horoscope": utils.horoscope_for(selected, zodiac.key) if zodiac else None,
        "affirmation": utils.affirmation_for(selected),
        "tarot": tarot,
        "tarot_card": tarot.card_info if tarot else None,
        "last_roll": day_rolls.first(),
        "day_rolls": day_rolls[:DICE_HISTORY_LIMIT],
        "day_rolls_count": day_rolls.count(),
        "reveal": reveal,
    }
    return render(request, "core/fun.html", context)


def _fun_action_day(request):
    """День действия из POST. Возвращает (day, error_message)."""
    day = utils.parse_date_param(request.POST.get("date"))
    if day is None:
        return None, "Не удалось определить день."
    if day > utils.today():
        return day, "Для будущего дня карту и бросок получить нельзя — дождитесь этого дня."
    return day, None


@require_POST
def tarot_draw(request):
    day, error = _fun_action_day(request)
    if error:
        messages.error(request, error)
        return redirect(fun_url(day) if day else "core:fun")

    profile_obj = Profile.get_solo()
    try:
        with transaction.atomic():
            draw, created = TarotDraw.objects.get_or_create(
                profile=profile_obj,
                date=day,
                defaults={"card": _random_card_key()},
            )
    except IntegrityError:  # параллельный запрос успел создать карту
        draw, created = TarotDraw.objects.get(profile=profile_obj, date=day), False

    if created:
        request.session[REVEAL_SESSION_KEY] = "tarot"
    else:
        messages.info(request, "Карта на этот день уже вытянута — она не меняется.")
    return redirect(fun_url(day) + "#tarot")


@require_POST
def dice_roll(request):
    day, error = _fun_action_day(request)
    if error:
        messages.error(request, error)
        return redirect(fun_url(day) if day else "core:fun")

    DiceRoll.objects.create(date=day, value=_roll_die())
    request.session[REVEAL_SESSION_KEY] = "dice"
    return redirect(fun_url(day) + "#dice")


# ---------------------------------------------------------------------------
# Новости
# ---------------------------------------------------------------------------

def news_view(request):
    """Оболочка страницы: skeleton сразу, лента подгружается fetch'ем из news_feed."""
    profile_obj = Profile.get_solo()
    return render(request, "core/news.html", {"profile": profile_obj})


def news_feed(request):
    """Лента новостей. Для fetch — HTML-фрагмент, при прямом открытии — целая страница
    (работает без JavaScript)."""
    profile_obj = Profile.get_solo()
    result = news.get_news(profile_obj.interests)
    ranked = news.rank_news(result.items, profile_obj)
    context = {
        "profile": profile_obj,
        "result": result,
        "ranked": ranked,
        "matched_count": sum(1 for r in ranked if r.matched_topics),
        "interest_score": news.INTEREST_SCORE,
    }
    is_fragment = request.headers.get("X-Requested-With") == "fetch"
    template = "core/_news_feed.html" if is_fragment else "core/news_feed_page.html"
    response = render(request, template, context)
    patch_vary_headers(response, ["X-Requested-With"])
    return response
