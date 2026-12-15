from django.contrib import admin

from .models import Habit, HabitLog, Profile

admin.site.register(Profile)
admin.site.register(HabitLog)


@admin.register(Habit)
class HabitAdmin(admin.ModelAdmin):
    list_display = ("title", "color", "schedule_display", "archived")
    list_filter = ("archived",)
