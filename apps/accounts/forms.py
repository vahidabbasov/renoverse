from django import forms
from django.contrib.auth import password_validation

from .models import Role, User
from .team import assignable_roles, manageable_stores

#: Roles that see every store and don't need a store picked.
COMPANY_WIDE = {Role.CEO, Role.WAREHOUSE_MANAGER, Role.ACCOUNTANT}


class PersonForm(forms.ModelForm):
    """Add or edit a person. What you can pick depends on your own role."""

    class Meta:
        model = User
        fields = ["first_name", "last_name", "company", "username", "email", "phone",
                  "role", "stores"]  # fmt: skip
        widgets = {
            "stores": forms.CheckboxSelectMultiple,
            "phone": forms.TextInput({"type": "tel"}),
        }
        labels = {"company": "Company (subcontractors)", "stores": "Works at"}
        help_texts = {"username": "What they type to sign in. Letters, numbers and . _ - only."}

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.fields["role"].choices = assignable_roles(actor)
        self.fields["stores"].queryset = manageable_stores(actor)
        self.fields["stores"].required = False
        self.fields["email"].required = False
        editing_self = self.instance.pk == actor.pk
        if editing_self:
            # No one changes their own role or store access.
            self.fields["role"].disabled = True
            self.fields["stores"].disabled = True
            self.fields["role"].choices = [(self.instance.role, self.instance.role_label)]

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        stores = cleaned.get("stores")
        if not cleaned.get("first_name") and not cleaned.get("company"):
            self.add_error("first_name", "Add a first name, or a company for a subcontractor.")
        if role and role not in COMPANY_WIDE and not stores and self.instance.pk != self.actor.pk:
            self.add_error("stores", "Pick at least one store this person works at.")
        return cleaned


class NewPersonForm(PersonForm):
    password = forms.CharField(
        label="Temporary password",
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text="Share it with them privately. They'll be asked to choose their own the "
        "first time they sign in.",
    )

    def clean_password(self):
        password = self.cleaned_data["password"]
        password_validation.validate_password(password)
        return password

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password"])
        user.must_change_password = True
        if commit:
            user.save()
            self.save_m2m()
        return user


class ResetPasswordForm(forms.Form):
    password = forms.CharField(
        label="New temporary password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean_password(self):
        password = self.cleaned_data["password"]
        password_validation.validate_password(password)
        return password
