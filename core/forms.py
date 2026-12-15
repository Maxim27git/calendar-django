from django import forms

from .constants import TOPICS
from .models import Profile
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
