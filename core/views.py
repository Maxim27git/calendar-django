from django.contrib import messages
from django.shortcuts import redirect, render

from .forms import ProfileForm
from .models import Profile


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
