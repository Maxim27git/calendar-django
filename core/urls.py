from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "core"

urlpatterns = [
    # Дашборд появится на следующих этапах; пока корень ведёт на профиль.
    path("", RedirectView.as_view(pattern_name="core:profile", permanent=False), name="dashboard"),
    path("profile/", views.profile, name="profile"),
]
