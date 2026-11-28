from datetime import datetime, timedelta

from django import forms
from django.utils import timezone

from .access import bookable_people, stores_for
from .models import Appointment

DURATIONS = [
    (30, "30 minutes"),
    (60, "1 hour"),
    (90, "1½ hours"),
    (120, "2 hours"),
    (180, "3 hours"),
    (240, "Half day"),
]


class AppointmentForm(forms.Form):
    kind = forms.ChoiceField(label="Type", choices=Appointment.Kind.choices)
    title = forms.CharField(
        label="Title", max_length=160, required=False,
        help_text="Leave empty to use the type and customer name.",
    )  # fmt: skip
    day = forms.DateField(label="Date", widget=forms.DateInput(attrs={"type": "date"}))
    start = forms.TimeField(
        label="Start", widget=forms.TimeInput(attrs={"type": "time", "step": 900})
    )
    duration = forms.TypedChoiceField(label="Length", choices=DURATIONS, coerce=int, initial=60)
    assigned_to = forms.ModelChoiceField(label="With", queryset=None, required=False,
                                         empty_label="Nobody yet")  # fmt: skip
    store = forms.ModelChoiceField(label="Store", queryset=None, empty_label=None)
    location = forms.CharField(label="Where", max_length=200, required=False)
    notes = forms.CharField(label="Notes", required=False, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, user, lead=None, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.lead, self.project = lead, project
        fixed_store = (lead and lead.store) or (project and project.store)
        if fixed_store:
            self.fields["store"].queryset = type(fixed_store).objects.filter(pk=fixed_store.pk)
        else:
            self.fields["store"].queryset = stores_for(user)
        self.fields["assigned_to"].queryset = bookable_people(fixed_store)
        self.fields["assigned_to"].label_from_instance = lambda u: (
            f"{u.display_name} · {u.role_label}"
        )

    def clean(self):
        data = super().clean()
        if data.get("day") and data.get("start") is not None:
            tz = timezone.get_current_timezone()
            data["starts_at"] = datetime.combine(data["day"], data["start"], tzinfo=tz)
            data["ends_at"] = data["starts_at"] + timedelta(minutes=data.get("duration") or 60)
        if not data.get("title"):
            kind = dict(Appointment.Kind.choices).get(data.get("kind"), "Appointment")
            who = self.lead.customer.name if self.lead else (
                self.project.customer.name if self.project else "")  # fmt: skip
            data["title"] = f"{kind} · {who}" if who else kind
        return data

    @classmethod
    def initial_for(cls, appointment):
        local = timezone.localtime(appointment.starts_at)
        minutes = int((appointment.ends_at - appointment.starts_at).total_seconds() // 60)
        return {
            "kind": appointment.kind, "title": appointment.title, "day": local.date(),
            "start": local.time().replace(second=0, microsecond=0),
            "duration": min((d for d, _ in DURATIONS), key=lambda d: abs(d - minutes)),
            "assigned_to": appointment.assigned_to_id, "store": appointment.store_id,
            "location": appointment.location, "notes": appointment.notes,
        }  # fmt: skip
