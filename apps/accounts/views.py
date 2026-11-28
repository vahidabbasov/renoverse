from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods, require_POST

from .decorators import require
from .demo import demo_enabled, demo_logins
from .forms import NewPersonForm, PersonForm, ResetPasswordForm
from .models import Role
from .permissions import Action, Area, can
from .team import can_manage, manageable_stores, visible_people

DEMO_LOCKED = "That's turned off for demo logins, so the demo stays the same for everyone."


class RenoverseLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if demo_enabled():
            context["demo_logins"] = demo_logins()
            context["demo_password"] = settings.DEMO_PASSWORD
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        if form.get_user().is_demo:
            messages.info(
                self.request,
                "You're signed in with a demo login. Click around freely: the sample "
                "data resets every day.",
            )
        return response


class RenoversePasswordChangeView(PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("core:home")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_demo:
            messages.info(request, DEMO_LOCKED)
            return redirect("core:home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        user = form.user
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password"])
        update_session_auth_hash(self.request, user)
        messages.success(self.request, "Your new password is saved.")
        return response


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


# ---------- Team ----------


def get_person_for(actor, pk):
    return get_object_or_404(visible_people(actor), pk=pk)


@require(Area.USERS)
def team_list(request):
    actor = request.user
    people = visible_people(actor)
    query = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    store = request.GET.get("store", "")
    status = request.GET.get("status", "active")
    if query:
        people = people.filter(
            Q(first_name__icontains=query) | Q(last_name__icontains=query)
            | Q(company__icontains=query) | Q(username__icontains=query)
        )  # fmt: skip
    if role in Role.values:
        people = people.filter(role=role)
    if store.isdigit():
        people = people.filter(stores__pk=int(store))
    if status == "active":
        people = people.filter(is_active=True)
    elif status == "inactive":
        people = people.filter(is_active=False)
    order = {value: i for i, (value, _) in enumerate(Role.choices)}
    rows = sorted(
        people.distinct(), key=lambda p: (order.get(p.effective_role, 99), p.display_name)
    )
    return render(
        request,
        "accounts/team.html",
        {
            "rows": [{"person": p, "manageable": can_manage(actor, p)} for p in rows],
            "roles": Role.choices,
            "stores": manageable_stores(actor),
            "filters": {"q": query, "role": role, "store": store, "status": status},
            "can_add": can(actor, Area.USERS, Action.CREATE),
        },
    )


@require(Area.USERS, Action.CREATE)
def person_new(request):
    if request.user.is_demo:
        messages.info(request, DEMO_LOCKED)
        return redirect("accounts:team")
    form = NewPersonForm(request.POST or None, actor=request.user)
    if request.method == "POST" and form.is_valid():
        person = form.save()
        messages.success(
            request,
            f"{person.display_name} added. They'll choose their own password the first "
            "time they sign in.",
        )
        return redirect("accounts:team")
    return render(request, "accounts/person_form.html", {"form": form, "is_new": True})


@require(Area.USERS)
def person_edit(request, pk):
    person = get_person_for(request.user, pk)
    if not (can_manage(request.user, person) or person == request.user):
        raise PermissionDenied
    form = PersonForm(request.POST or None, instance=person, actor=request.user)
    if request.method == "POST" and request.user.is_demo:
        messages.info(request, DEMO_LOCKED)
        return redirect("accounts:team")
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Saved changes for {person.display_name}.")
        return redirect("accounts:team")
    return render(
        request,
        "accounts/person_form.html",
        {
            "form": form,
            "person": person,
            "is_new": False,
            "is_self": person == request.user,
            "can_manage": can_manage(request.user, person),
            "reset_form": ResetPasswordForm(),
        },
    )


@require_POST
@require(Area.USERS, Action.EDIT)
def person_toggle_active(request, pk):
    person = get_person_for(request.user, pk)
    if person == request.user or not can_manage(request.user, person):
        raise PermissionDenied
    person.is_active = not person.is_active
    person.save(update_fields=["is_active"])
    if person.is_active:
        messages.success(request, f"{person.display_name} can sign in again.")
    else:
        messages.success(
            request, f"{person.display_name} can no longer sign in. Their history stays."
        )
    return redirect("accounts:person_edit", pk=person.pk)


@require_POST
@require(Area.USERS, Action.EDIT)
def person_reset_password(request, pk):
    person = get_person_for(request.user, pk)
    if person == request.user or not can_manage(request.user, person):
        raise PermissionDenied
    form = ResetPasswordForm(request.POST)
    if form.is_valid():
        person.set_password(form.cleaned_data["password"])
        person.must_change_password = True
        person.save()
        messages.success(
            request, f"Temporary password set. {person.display_name} will choose a new one."
        )
    else:
        messages.error(request, " ".join(form.errors.get("password", ["Try a stronger password."])))
    return redirect("accounts:person_edit", pk=person.pk)
