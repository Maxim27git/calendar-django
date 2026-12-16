from django.contrib import admin

from .models import DiceRoll, Habit, HabitLog, Profile, TarotDraw

admin.site.register(Profile)
admin.site.register(HabitLog)
admin.site.register(TarotDraw)
admin.site.register(DiceRoll)


@admin.register(Habit)
class HabitAdmin(admin.ModelAdmin):
    list_display = ("title", "color", "schedule_display", "archived")
    list_filter = ("archived",)
