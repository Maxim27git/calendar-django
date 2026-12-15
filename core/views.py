from collections import Counter, defaultdict
from datetime import timedelta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import utils
from .constants import WEEKDAYS
from .forms import HABIT_COLORS, HabitForm, ProfileForm
from .models import Habit, HabitLog, Profile

HISTORY_DAYS = 14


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


def calendar_view(request):
    raw = request.GET.get("date")
    selected = utils.parse_date_param(raw, default=None)
    if selected is None:
        if raw:
            messages.error(request, "Некорректная дата в адресе — показан сегодняшний день.")
        selected = utils.today()
    return render(request, "core/calendar.html", _calendar_context(selected))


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
