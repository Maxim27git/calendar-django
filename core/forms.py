import re

from django import forms

from .constants import TOPICS, WEEKDAYS
from .models import Habit, Profile
from .utils import validate_birth_date


class ProfileForm(forms.ModelForm):
    birth_date = forms.DateField(
        label="Дата рождения",
        input_formats=["%Y-%m-%d", "%d.%m.%Y"],
        widget=forms.TextInput(attrs={
            "placeholder": "дд.мм.гггг",
            "autocomplete": "off",
            "inputmode": "numeric",
        }),
        error_messages={
            "required": "Укажите дату рождения.",
            "invalid": "Такой даты не существует. Проверьте день, месяц и год.",
        },
    )
    interests = forms.MultipleChoiceField(
        label="Интересы",
        choices=TOPICS,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="По интересам подбираются новости.",
    )

    class Meta:
        model = Profile
        fields = ["name", "birth_date", "interests"]
        widgets = {"name": forms.TextInput(attrs={"placeholder": "Как к вам обращаться", "autocomplete": "given-name"})}

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        validate_birth_date(value)
        return value

    def clean_name(self):
        return self.cleaned_data["name"].strip()


HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
HABIT_COLORS = ["#4f7cff", "#22a06b", "#f5a524", "#e5484d", "#8e4ec6", "#12a5b0"]


class HabitForm(forms.ModelForm):
    schedule = forms.TypedMultipleChoiceField(
        label="Дни недели",
        choices=WEEKDAYS,
        coerce=int,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Не выбрано ни одного дня — привычка ежедневная.",
    )

    class Meta:
        model = Habit
        fields = ["title", "color", "schedule"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Например, «Зарядка»", "maxlength": 100}),
            "color": forms.TextInput(attrs={"type": "color"}),
        }
        error_messages = {"title": {"required": "Введите название привычки."}}

    def clean_title(self):
        title = self.cleaned_data["title"].strip()
        if not title:
            raise forms.ValidationError("Введите название привычки.")
        # iexact в SQLite регистронезависим только для ASCII — сравниваем в Python.
        others = Habit.objects.filter(archived=False).exclude(pk=self.instance.pk)
        if any(t.casefold() == title.casefold() for t in others.values_list("title", flat=True)):
            raise forms.ValidationError("Активная привычка с таким названием уже есть.")
        return title

    def clean_color(self):
        color = self.cleaned_data["color"]
        if not HEX_COLOR_RE.match(color):
            raise forms.ValidationError("Цвет должен быть в формате #RRGGBB.")
        return color.lower()

    def clean_schedule(self):
        return sorted(set(self.cleaned_data["schedule"]))
