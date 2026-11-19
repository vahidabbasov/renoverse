from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.views import LoginView
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .models import Role


class RenoverseLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True


@require_http_methods(["GET", "POST"])
def dev_login_as(request):
    """Development helper: sign in as any demo user to see what each role sees.

    Only exists while DEBUG is on, so it can never be used on a live site.
    """
    if not settings.DEBUG:
        raise Http404
    User = get_user_model()
    if request.method == "POST":
        user = get_object_or_404(User, pk=request.POST.get("user_id"), is_active=True)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("core:home")
    order = {value: index for index, (value, _) in enumerate(Role.choices)}
    people = sorted(
        User.objects.filter(is_active=True).prefetch_related("stores"),
        key=lambda u: (order.get(u.effective_role, 99), u.display_name),
    )
    return render(request, "accounts/dev_login_as.html", {"people": people})
