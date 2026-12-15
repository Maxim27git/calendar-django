from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "core"

urlpatterns = [
    # Дашборд появится на следующих этапах; пока корень ведёт на профиль.
    path("", RedirectView.as_view(pattern_name="core:profile", permanent=False), name="dashboard"),
    path("profile/", views.profile, name="profile"),
    path("calendar/", views.calendar_view, name="calendar"),
    path("calendar/habits/new/", views.habit_create, name="habit_create"),
    path("calendar/habits/<int:pk>/toggle/", views.habit_toggle, name="habit_toggle"),
    path("calendar/habits/<int:pk>/archive/", views.habit_archive, name="habit_archive"),
]
