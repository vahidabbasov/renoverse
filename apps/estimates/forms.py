from django import forms

from .models import PRICE_FIELDS, PriceChange


class PriceChangeForm(forms.ModelForm):
    class Meta:
        model = PriceChange
        fields = [*PRICE_FIELDS, "reason"]
        labels = {
            "unit_cost": "Our cost per unit ($)",
            "unit_price": "Customer price per unit ($)",
            "is_active": "Available for new estimates",
            "reason": "Why the change?",
        }
        widgets = {"reason": forms.TextInput(attrs={"placeholder": "Supplier raised prices 8%"})}

    def __init__(self, *args, item=None, show_costs=True, **kwargs):
        initial = kwargs.pop("initial", {}) or {}
        if item is not None:
            initial.update({f: getattr(item, f) for f in PRICE_FIELDS})
        super().__init__(*args, initial=initial, **kwargs)
        self.item = item
        if not show_costs:
            # Roles that can't see costs can't change them either.
            self.fields["unit_cost"].disabled = True
            if item is None:
                self.fields["unit_cost"].initial = 0

    def clean(self):
        cleaned = super().clean()
        cost, price = cleaned.get("unit_cost"), cleaned.get("unit_price")
        if cost is not None and cost < 0:
            self.add_error("unit_cost", "Cost can't be negative.")
        if price is not None and price < 0:
            self.add_error("unit_price", "Price can't be negative.")
        if self.item is not None and not self.has_changed_prices_or_details():
            raise forms.ValidationError("Nothing changed yet.")
        return cleaned

    def has_changed_prices_or_details(self) -> bool:
        return any(f in self.changed_data for f in PRICE_FIELDS)
