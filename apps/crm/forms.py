from django import forms
from django.db.models import Q

from apps.accounts.models import Role, Store, User

from .models import Activity, Customer, ProjectType, Source, Stage, normalize_phone


def stores_for(user):
    if user.effective_role in {Role.CEO, Role.WAREHOUSE_MANAGER, Role.ACCOUNTANT}:
        return Store.objects.filter(is_active=True)
    return user.stores.filter(is_active=True)


def designers_for(stores):
    return (
        User.objects.filter(is_active=True, role__in=[Role.DESIGNER, Role.STORE_MANAGER])
        .filter(stores__in=stores)
        .distinct()
    )


class LeadDetailsMixin(forms.Form):
    """Fields shared by the new-lead and edit-lead forms."""

    project_types = forms.MultipleChoiceField(
        choices=ProjectType.choices,
        widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "Pick at least one kind of project."},
    )
    estimated_value = forms.DecimalField(
        required=False, min_value=0, max_digits=10, decimal_places=2, label="Estimated value ($)"
    )
    designer = forms.ModelChoiceField(
        queryset=User.objects.none(), required=False, empty_label="Not assigned yet"
    )
    next_step = forms.CharField(max_length=160, required=False)
    next_step_date = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"}), label="Next step date"
    )


class NewLeadForm(LeadDetailsMixin):
    first_name = forms.CharField(max_length=80)
    last_name = forms.CharField(max_length=80, required=False)
    phone = forms.CharField(max_length=30, widget=forms.TextInput(attrs={"type": "tel"}))
    email = forms.EmailField(required=False)
    source = forms.ChoiceField(
        choices=[("", "How did they find us?"), *Source.choices], label="Lead source"
    )
    referred_by = forms.CharField(max_length=120, required=False, label="Referred by")
    store = forms.ModelChoiceField(queryset=Store.objects.none(), empty_label=None)
    street = forms.CharField(max_length=160, label="Street address")
    city = forms.CharField(max_length=80)
    state = forms.CharField(max_length=2, initial="MD")
    zip_code = forms.CharField(max_length=10, label="ZIP")
    duplicate_choice = forms.CharField(required=False, widget=forms.HiddenInput)

    field_order = [
        "first_name", "last_name", "phone", "email", "source", "referred_by",
        "street", "city", "state", "zip_code",
        "store", "project_types", "estimated_value", "designer", "next_step", "next_step_date",
    ]  # fmt: skip

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        stores = stores_for(user)
        self.fields["store"].queryset = stores
        self.fields["designer"].queryset = designers_for(stores)
        if user.effective_role == Role.DESIGNER:
            self.fields["designer"].initial = user.pk
        self.duplicates = []

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if len(normalize_phone(phone)) < 10:
            raise forms.ValidationError("Enter a 10-digit phone number.")
        return phone

    def clean_state(self):
        return self.cleaned_data["state"].strip().upper()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("source") == Source.REFERRAL and not cleaned.get("referred_by"):
            self.add_error("referred_by", "Who referred them? It helps thank the right person.")
        phone = cleaned.get("phone")
        email = (cleaned.get("email") or "").lower()
        if phone and not self.errors:
            matches = Q(phone_digits=normalize_phone(phone))
            if email:
                matches |= Q(email=email)
            self.duplicates = list(Customer.objects.filter(matches).select_related("store")[:5])
            choice = cleaned.get("duplicate_choice") or ""
            valid = {"new", *(str(c.pk) for c in self.duplicates)}
            if self.duplicates and choice not in valid:
                raise forms.ValidationError(
                    "We already have a customer with this phone or email. "
                    "Choose whether to add this lead to them or create a new customer."
                )
        return cleaned

    def existing_customer(self):
        choice = self.cleaned_data.get("duplicate_choice")
        for customer in self.duplicates:
            if str(customer.pk) == choice:
                return customer
        return None


CUSTOMER_FIELDS = ["first_name", "last_name", "phone", "email", "source", "referred_by"]
HOME_FIELDS = ["street", "city", "state", "zip_code"]
LEAD_FIELDS = ["project_types", "estimated_value", "designer", "next_step", "next_step_date"]


class EditLeadForm(LeadDetailsMixin):
    """Edit the customer, their address and the lead in one place."""

    first_name = forms.CharField(max_length=80)
    last_name = forms.CharField(max_length=80, required=False)
    phone = forms.CharField(max_length=30, widget=forms.TextInput(attrs={"type": "tel"}))
    email = forms.EmailField(required=False)
    source = forms.ChoiceField(choices=Source.choices, label="Lead source")
    referred_by = forms.CharField(max_length=120, required=False, label="Referred by")
    street = forms.CharField(max_length=160, label="Street address")
    city = forms.CharField(max_length=80)
    state = forms.CharField(max_length=2)
    zip_code = forms.CharField(max_length=10, label="ZIP")

    def __init__(self, *args, lead, **kwargs):
        self.lead = lead
        initial = {name: getattr(lead, name) for name in LEAD_FIELDS}
        initial["designer"] = lead.designer_id
        initial.update({name: getattr(lead.customer, name) for name in CUSTOMER_FIELDS})
        initial.update({name: getattr(lead.home, name) for name in HOME_FIELDS})
        super().__init__(*args, initial=initial, **kwargs)
        self.fields["designer"].queryset = designers_for(Store.objects.filter(pk=lead.store_id))

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        digits = normalize_phone(phone)
        if len(digits) < 10:
            raise forms.ValidationError("Enter a 10-digit phone number.")
        other = (
            Customer.objects.filter(phone_digits=digits).exclude(pk=self.lead.customer_id).first()
        )
        if other:
            raise forms.ValidationError(f"{other.name} already uses this phone number.")
        return phone

    def clean_state(self):
        return self.cleaned_data["state"].strip().upper()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("source") == Source.REFERRAL and not cleaned.get("referred_by"):
            self.add_error("referred_by", "Who referred them? It helps thank the right person.")
        return cleaned

    def changed_labels(self) -> list[str]:
        return [self.fields[name].label or name.replace("_", " ") for name in self.changed_data]

    def save(self):
        data = self.cleaned_data
        customer, home, lead = self.lead.customer, self.lead.home, self.lead
        for name in CUSTOMER_FIELDS:
            setattr(customer, name, data[name])
        for name in HOME_FIELDS:
            setattr(home, name, data[name])
        for name in LEAD_FIELDS:
            setattr(lead, name, data[name])
        customer.save()
        home.save()
        lead.save()
        return lead


class MoveStageForm(forms.Form):
    stage = forms.ChoiceField(choices=Stage.choices)
    lost_reason = forms.CharField(max_length=200, required=False)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("stage") == Stage.LOST and not cleaned.get("lost_reason"):
            self.add_error("lost_reason", "Add a short reason so we learn from lost leads.")
        return cleaned


class ActivityForm(forms.ModelForm):
    class Meta:
        model = Activity
        fields = ["kind", "body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 3, "placeholder": "What happened?"})}
        labels = {"kind": "Type", "body": "Details"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = [
            c for c in Activity.Kind.choices if c[0] != Activity.Kind.STAGE
        ]
