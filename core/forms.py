import json
import os
from decimal import Decimal
from django import forms
from .solid_food_reference import SOLID_NUTRIENTS
from django.contrib.auth.forms import AuthenticationForm
from .models import (
    GlucoseReading,
    GrowthMeasurement,
    MealEntry,
    MedicationEntry,
    MedicalAppointment,
    ChildProfile,
)


class PersistentAuthenticationForm(AuthenticationForm):
    remember_me = forms.BooleanField(
        required=False,
        initial=True,
        label="Να παραμείνω συνδεδεμένος",
        help_text="Σε προσωπική συσκευή, η σύνδεση μπορεί να παραμείνει ενεργή έως 90 ημέρες.",
    )


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, attrs=None, format=None):
        # HTML date inputs require YYYY-MM-DD. Without an explicit format,
        # localized Greek rendering can appear blank when editing an existing
        # record, forcing the user to enter the date again.
        super().__init__(attrs=attrs, format=format or "%Y-%m-%d")


class TimeInput(forms.TimeInput):
    input_type = "time"

    def __init__(self, attrs=None, format=None):
        # Keep existing times visible on every edit form.
        super().__init__(attrs=attrs, format=format or "%H:%M")


SOLID_FOOD_CHOICES = [
    ("", "— Χωρίς στερεά —"),
    ("rice_cereal", "HiPP 100% ρύζι χωρίς γάλα (ξηρή σκόνη)"),
    ("oat_cereal", "HiPP 100% βρώμη χωρίς γάλα (ξηρή σκόνη)"),
    ("potato", "Βρασμένη πατάτα"),
    ("red_lentils", "Κόκκινες φακές"),
    ("chickpeas", "Ρεβίθια"), ("beans", "Φασόλια"),
    ("zucchini", "Κολοκυθάκι"), ("broccoli", "Μπρόκολο"),
    ("cauliflower", "Κουνουπίδι"), ("spinach", "Σπανάκι"),
    ("green_beans", "Φασολάκια"), ("celery", "Σέλινο"),
    ("cucumber", "Αγγούρι"), ("chicken", "Κοτόπουλο"),
    ("turkey", "Γαλοπούλα"), ("beef", "Μοσχάρι"),
    ("lamb", "Αρνί"), ("white_fish", "Λευκό ψάρι"),
    ("egg", "Αυγό"), ("olive_oil", "Ελαιόλαδο"),
    ("other", "Άλλο"),
]


class MealEntryForm(forms.ModelForm):
    same_as_scheduled = forms.BooleanField(
        required=False,
        initial=True,
        label="Ώρα έναρξης ίδια με την προγραμματισμένη ώρα",
    )

    class Meta:
        model = MealEntry
        fields = [
            "date",
            "scheduled_time",
            "actual_time",
            "finished_time",
            "offered_ml",
            "remaining_ml",
            "consumed_ml",
            "oral_ml",
            "tube_ml",
            "tube_route",
            "prepared_volume_ml",
            "formula",
            "supplement",
            "status",
            "notes",
        ]
        labels = {
            "scheduled_time": "Προγραμματισμένη ώρα γεύματος",
            "actual_time": "Ώρα έναρξης γεύματος",
            "finished_time": "Ώρα ολοκλήρωσης γεύματος",
            "formula": "Frisolac AC (κοφτές μεζούρες)",
            "prepared_volume_ml": "Τελικός όγκος παρασκευασμένου γάλακτος (ml)",
            "supplement": "Maxijul — 1 κουταλιά = 5 g",
            "consumed_ml": "Σύνολο που έλαβε (ml)",
            "oral_ml": "Ποσότητα από στόμα (ml)",
            "tube_ml": "Ποσότητα μέσω σωλήνα (ml)",
            "tube_route": "Τρόπος χορήγησης μέσω σωλήνα",
        }
        widgets = {
            "date": DateInput(),
            "scheduled_time": TimeInput(format="%H:%M"),
            "actual_time": TimeInput(format="%H:%M"),
            "finished_time": TimeInput(format="%H:%M"),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "offered_ml": forms.NumberInput(attrs={"inputmode": "numeric", "min": "0", "step": "1"}),
            "remaining_ml": forms.NumberInput(attrs={"inputmode": "numeric", "min": "0", "step": "1"}),
            "consumed_ml": forms.NumberInput(attrs={"inputmode": "numeric", "min": "0", "step": "1"}),
            "oral_ml": forms.NumberInput(attrs={"inputmode": "numeric", "min": "0", "step": "1"}),
            "tube_ml": forms.NumberInput(attrs={"inputmode": "numeric", "min": "0", "step": "1"}),
            "prepared_volume_ml": forms.NumberInput(attrs={"inputmode": "numeric", "min": "1", "step": "1"}),
            "formula": forms.TextInput(attrs={"inputmode": "decimal"}),
            "supplement": forms.TextInput(attrs={"inputmode": "decimal"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields([
            "date",
            "scheduled_time",
            "same_as_scheduled",
            "actual_time",
            "finished_time",
            "offered_ml",
            "remaining_ml",
            "consumed_ml",
            "oral_ml",
            "tube_ml",
            "tube_route",
            "prepared_volume_ml",
            "formula",
            "supplement",
            "status",
            "notes",
        ])

        # A current tube amount always means gastrostomy. Keep historical NG
        # and unknown positive tube volumes distinct, without relabelling them.
        self.legacy_tube_route = bool(self.instance.pk and (
            self.instance.tube_route == "ngt" or
            ((self.instance.tube_ml or 0) > 0 and not self.instance.tube_route)
        ))
        if not (self.instance.pk and self.instance.tube_route == "ngt"):
            self.fields["tube_route"].choices = [
                choice for choice in self.fields["tube_route"].choices
                if choice[0] != "ngt"
            ]
        if not self.legacy_tube_route:
            self.fields["tube_route"].widget = forms.HiddenInput()
            self.fields["tube_ml"].label = "Γαστροστομία (ml)"
        else:
            self.fields["tube_ml"].label = "Μέσω σωλήνα (ιστορική καταχώριση, ml)"

        # Three independent food rows; actual consumed grams, not offered grams.
        # Nutrient reference values must come from the label or an approved source.
        saved_foods = self.instance.solid_foods or []
        self.solid_field_names = []
        self.solid_catalog = SOLID_NUTRIENTS
        try:
            self.solid_equivalents = json.loads(os.environ.get("GIORGOS_SOLID_EQUIVALENTS_JSON", "{}"))
            if not isinstance(self.solid_equivalents, dict):
                self.solid_equivalents = {}
        except (ValueError, TypeError):
            self.solid_equivalents = {}
        self.solid_milk_target = [
            os.environ.get("GIORGOS_MILK_ONLY_TARGET_MIN_ML", ""),
            os.environ.get("GIORGOS_MILK_ONLY_TARGET_MAX_ML", ""),
        ]
        for i in range(1, max(3, len(saved_foods)) + 1):
            previous = saved_foods[i - 1] if i <= len(saved_foods) else {}
            fields = {
                "food": forms.ChoiceField(choices=SOLID_FOOD_CHOICES, required=False, label=f"Στερεά {i} — τρόφιμο"),
                "grams": forms.DecimalField(required=False, min_value=0, max_value=2000, max_digits=5, decimal_places=1, label=f"Στερεά {i} — γραμμάρια που έφαγε"),
                "kcal": forms.DecimalField(required=False, min_value=0, max_value=900, max_digits=5, decimal_places=1, label=f"Στερεά {i} — kcal ανά 100 g (ετικέτα/εγκεκριμένη πηγή)"),
                "carbs": forms.DecimalField(required=False, min_value=0, max_value=100, max_digits=4, decimal_places=1, label=f"Στερεά {i} — υδατάνθρακες ανά 100 g (ετικέτα/εγκεκριμένη πηγή)"),
            }
            for key, field in fields.items():
                name = f"solid_{i}_{key}"
                self.fields[name] = field
                self.solid_field_names.append(name)
                self.initial[name] = previous.get(key)
            self.fields[f"solid_{i}_grams"].help_text = "Μόνο όσα έφαγε. Στις κρέμες ζυγίζουμε τη ξηρή σκόνη· το γάλα καταγράφεται στα ml. Για λάδι, ζύγισε σε g ή χρησιμοποίησε το ισοδύναμο βάρος από την ετικέτα."
        ordered = [name for name in self.fields if name not in self.solid_field_names]
        idx = ordered.index("offered_ml")
        self.order_fields(ordered[:idx] + self.solid_field_names + ordered[idx:])

        self.fields["prepared_volume_ml"].help_text = ("Όγκος ΟΛΗΣ της παρασκευής μετά την ανάμειξη, όχι μόνο τα ml που προσφέρθηκαν. " "Χρησιμοποίησε τον πραγματικό τελικό όγκο της συγκεκριμένης παρασκευής ώστε να υπολογίζονται σωστά οι θερμίδες.")
        self.fields["formula"].help_text = "Πόσες κοφτές μεζούρες Frisolac AC βάλατε σε όλη την παρασκευή (1 = 4,33 g)."
        self.fields["supplement"].help_text = "Πόσες κουταλιές Super Soluble Maxijul στην παρασκευή (1 = 5 g). Αν δεν βάλατε, γράψτε 0."

        self.fields["oral_ml"].help_text = "Πραγματικά ml από το στόμα. Βάλε 0 αν δεν ήπιε από το στόμα."
        self.fields["tube_ml"].help_text = "Πραγματικά ml μέσω γαστροστομίας. Βάλε 0 αν δεν χρησιμοποιήθηκε."
        self.fields["tube_route"].help_text = "Επιβεβαίωσε την οδό της ιστορικής καταχώρισης." if self.legacy_tube_route else ""
        if self.legacy_tube_route:
            self.fields["tube_ml"].help_text = "Διατήρησε την πραγματική ιστορική ποσότητα."
        self.fields["finished_time"].help_text = (
            "Προαιρετική καταγραφή. Δεν αλλάζει την ώρα του επόμενου γεύματος."
        )
        self.fields["remaining_ml"].help_text = (
            "Προαιρετικό. Αν το συμπληρώσεις, το σύνολο υπολογίζεται αυτόματα: "
            "Προσφέρθηκαν − Έμεινε."
        )
        self.fields["consumed_ml"].help_text = (
            "Περιλαμβάνει στόμα και σωλήνα μία φορά. Υπολογίζεται αυτόματα από την κατανομή ή το «Έμεινε». "
            "Μπορείς επίσης να το γράψεις κανονικά όπως πριν."
        )

        if self.instance and self.instance.pk:
            self.fields["same_as_scheduled"].initial = bool(
                self.instance.actual_time
                and self.instance.scheduled_time
                and self.instance.actual_time == self.instance.scheduled_time
            )

    def clean(self):
        cleaned = super().clean()
        scheduled_time = cleaned.get("scheduled_time")
        if cleaned.get("same_as_scheduled") and scheduled_time:
            cleaned["actual_time"] = scheduled_time

        offered = cleaned.get("offered_ml")
        remaining = cleaned.get("remaining_ml")
        consumed = cleaned.get("consumed_ml")

        if remaining is not None:
            if offered is None:
                self.add_error(
                    "remaining_ml",
                    "Για να υπολογιστεί πόσο ήπιε, συμπλήρωσε πρώτα πόσα ml προσφέρθηκαν.",
                )
            elif remaining > offered:
                self.add_error(
                    "remaining_ml",
                    "Το υπόλοιπο δεν μπορεί να είναι μεγαλύτερο από όσα ml προσφέρθηκαν.",
                )
            else:
                cleaned["consumed_ml"] = offered - remaining
        elif offered is not None and consumed is not None:
            if consumed > offered:
                self.add_error(
                    "consumed_ml",
                    "Η ποσότητα που ήπιε δεν μπορεί να είναι μεγαλύτερη από όσα ml προσφέρθηκαν.",
                )
            else:
                cleaned["remaining_ml"] = offered - consumed

        oral = cleaned.get("oral_ml")
        tube = cleaned.get("tube_ml")
        route = cleaned.get("tube_route") or ""
        total = cleaned.get("consumed_ml")
        split_supplied = oral is not None or tube is not None
        legacy_unsplit = bool(
            self.instance.pk and self.instance.oral_ml is None
            and self.instance.tube_ml is None
        )

        if split_supplied:
            oral = oral if oral is not None else 0
            tube = tube if tube is not None else 0
            cleaned["oral_ml"] = oral
            cleaned["tube_ml"] = tube
            if total is None:
                cleaned["consumed_ml"] = oral + tube
                total = oral + tube
                if offered is not None and remaining is None and total <= offered:
                    cleaned["remaining_ml"] = offered - total
            if total is not None and oral + tube != total:
                self.add_error(
                    "oral_ml",
                    "Το άθροισμα από στόμα + σωλήνα πρέπει να ισούται με τα συνολικά ml.",
                )
            allowed_routes = {"gastrostomy"}
            if self.instance.pk and self.instance.tube_route == "ngt":
                allowed_routes.add("ngt")
            if tube > 0:
                if not self.legacy_tube_route:
                    cleaned["tube_route"] = "gastrostomy"
                elif route not in allowed_routes:
                    self.add_error("tube_route", "Επιβεβαίωσε την ιστορική οδό σίτισης.")
            else:
                cleaned["tube_route"] = ""
        elif not legacy_unsplit and cleaned.get("status") != "missed" and total is not None:
            self.add_error(
                "oral_ml",
                "Συμπλήρωσε τα ml από στόμα και από σωλήνα (0 αν δεν χρησιμοποιήθηκε).",
            )
        solid_foods = []
        for i in range(1, len(self.solid_field_names) // 4 + 1):
            prefix = f"solid_{i}_"
            food = cleaned.get(prefix + "food")
            grams = cleaned.get(prefix + "grams")
            kcal = cleaned.get(prefix + "kcal")
            carbs = cleaned.get(prefix + "carbs")
            if not food:
                if any(value is not None for value in (grams, kcal, carbs)):
                    self.add_error(prefix + "food", "Επίλεξε τρόφιμο.")
                continue
            if grams is None:
                self.add_error(prefix + "grams", "Καταχώρισε την πραγματική ποσότητα που καταναλώθηκε (0 αν δεν έφαγε).")
                continue
            ref = SOLID_NUTRIENTS.get(food, {})
            # Store a per-meal snapshot; estimates are never glucose equivalents.
            if kcal is None and ref.get("kcal") is not None:
                kcal = Decimal(str(ref["kcal"]))
            if carbs is None and ref.get("carbs") is not None:
                carbs = Decimal(str(ref["carbs"]))
            solid_foods.append({
                "food": food, "label": dict(SOLID_FOOD_CHOICES)[food],
                "grams": str(grams),
                "kcal": str(kcal) if kcal is not None else None,
                "carbs": str(carbs) if carbs is not None else None,
                "nutrition_source": ref.get("source", ""),
            })
        cleaned["solid_foods"] = solid_foods
        return cleaned

    def save(self, commit=True):
        meal = super().save(commit=False)
        meal.solid_foods = self.cleaned_data["solid_foods"]
        if meal.oral_ml is not None or meal.tube_ml is not None:
            meal.nasogastric_tube_used = (
                (meal.tube_ml or 0) > 0 and meal.tube_route == "ngt"
            )
        if commit:
            meal.save()
            self.save_m2m()
        return meal


class GlucoseReadingForm(forms.ModelForm):
    class Meta:
        model = GlucoseReading
        fields = ["date", "time", "value", "context", "related_meal", "notes"]
        widgets = {
            "date": DateInput(),
            "time": TimeInput(format="%H:%M"),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        def meal_label(meal):
            meal_time = meal.actual_time or meal.scheduled_time
            time_text = meal_time.strftime("%H:%M") if meal_time else "—"
            amount_text = (
                f"{meal.consumed_ml} ml"
                if meal.consumed_ml is not None
                else "— ml"
            )
            return f"{meal.date:%d/%m/%Y} · Γεύμα {time_text} · {amount_text}"

        self.fields["related_meal"].label_from_instance = meal_label


class GrowthMeasurementForm(forms.ModelForm):
    class Meta:
        model = GrowthMeasurement
        fields = ["date", "weight_kg", "length_cm", "head_cm", "measured_by", "notes"]
        widgets = {
            "date": DateInput(),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }


class MedicationEntryForm(forms.ModelForm):
    class Meta:
        model = MedicationEntry
        fields = ["date", "time", "name", "dose", "unit", "notes"]
        widgets = {
            "date": DateInput(),
            "time": TimeInput(format="%H:%M"),
            "dose": forms.NumberInput(attrs={"min": "0", "step": "0.01", "inputmode": "decimal"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }


class MedicalAppointmentForm(forms.ModelForm):
    PROVIDER_CHOICES = [
        ("savvas", "Δρ Σάββας Σάββα - Παιδίατρος (Κλινική)"),
        ("grafakou", "Δρ Όλγα Γραφάκου (Κλινική ΝΑΜΙΙ)"),
        ("other", "Άλλο - να γράψω εγώ"),
    ]

    doctor_choice = forms.ChoiceField(
        label="Ιατρός / Κλινική",
        choices=PROVIDER_CHOICES,
        initial="savvas",
    )
    other_doctor = forms.CharField(
        label="Άλλος ιατρός",
        required=False,
        max_length=160,
        widget=forms.TextInput(attrs={"placeholder": "Γράψε το όνομα του ιατρού"}),
    )
    other_clinic = forms.CharField(
        label="Κλινική / νοσοκομείο",
        required=False,
        max_length=180,
        widget=forms.TextInput(attrs={"placeholder": "Προαιρετικά, γράψε κλινική ή νοσοκομείο"}),
    )

    class Meta:
        model = MedicalAppointment
        fields = [
            "date",
            "time",
            "purpose",
            "reminder_days_before",
            "status",
            "notes",
        ]
        widgets = {
            "date": DateInput(),
            "time": TimeInput(format="%H:%M"),
            "reminder_days_before": forms.NumberInput(attrs={"min": "0", "max": "90", "step": "1"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.order_fields([
            "date",
            "time",
            "doctor_choice",
            "other_doctor",
            "other_clinic",
            "purpose",
            "reminder_days_before",
            "status",
            "notes",
        ])

        if self.instance and self.instance.pk:
            doctor = (self.instance.doctor or "").strip()
            clinic = (self.instance.clinic or "").strip()

            if doctor == "Δρ Σάββας Σάββα - Παιδίατρος" and clinic == "Κλινική":
                self.fields["doctor_choice"].initial = "savvas"
            elif doctor == "Δρ Όλγα Γραφάκου" and clinic == "Κλινική ΝΑΜΙΙ":
                self.fields["doctor_choice"].initial = "grafakou"
            else:
                self.fields["doctor_choice"].initial = "other"
                self.fields["other_doctor"].initial = doctor
                self.fields["other_clinic"].initial = clinic

    def clean(self):
        cleaned = super().clean()
        choice = cleaned.get("doctor_choice")

        if choice == "savvas":
            cleaned["_resolved_doctor"] = "Δρ Σάββας Σάββα - Παιδίατρος"
            cleaned["_resolved_clinic"] = "Κλινική"
        elif choice == "grafakou":
            cleaned["_resolved_doctor"] = "Δρ Όλγα Γραφάκου"
            cleaned["_resolved_clinic"] = "Κλινική ΝΑΜΙΙ"
        elif choice == "other":
            other_doctor = (cleaned.get("other_doctor") or "").strip()
            other_clinic = (cleaned.get("other_clinic") or "").strip()

            if not other_doctor:
                self.add_error("other_doctor", "Γράψε το όνομα του ιατρού.")
            cleaned["_resolved_doctor"] = other_doctor
            cleaned["_resolved_clinic"] = other_clinic

        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.doctor = self.cleaned_data.get("_resolved_doctor", "")
        instance.clinic = self.cleaned_data.get("_resolved_clinic", "")

        if commit:
            instance.save()
            self.save_m2m()

        return instance





class FeedingScheduleForm(forms.ModelForm):
    feeding_interval_minutes = forms.TypedChoiceField(
        label="Διάστημα μεταξύ γευμάτων",
        coerce=int,
        choices=[
            (60, "1 ώρα"),
            (90, "1 ώρα 30 λεπτά"),
            (120, "2 ώρες"),
            (180, "3 ώρες"),
            (240, "4 ώρες"),
            (360, "6 ώρες"),
            (480, "8 ώρες"),
            (720, "12 ώρες"),
        ],
        help_text="Το διάστημα πρέπει να επαναλαμβάνεται ομοιόμορφα μέσα στο 24ωρο.",
    )

    class Meta:
        model = ChildProfile
        fields = [
            "feeding_schedule_start_time",
            "feeding_interval_minutes",
            "meal_notify_minutes_before",
        ]
        widgets = {
            "feeding_schedule_start_time": TimeInput(format="%H:%M"),
            "meal_notify_minutes_before": forms.NumberInput(
                attrs={"min": "0", "max": "180", "step": "1", "inputmode": "numeric"}
            ),
        }

    def clean_meal_notify_minutes_before(self):
        value = int(self.cleaned_data.get("meal_notify_minutes_before") or 0)
        if value < 0 or value > 180:
            raise forms.ValidationError("Βάλε τιμή από 0 έως 180 λεπτά.")
        return value

    def clean(self):
        cleaned = super().clean()
        interval = cleaned.get("feeding_interval_minutes")
        notify = cleaned.get("meal_notify_minutes_before")
        if interval and notify is not None and notify >= interval:
            self.add_error(
                "meal_notify_minutes_before",
                "Η ειδοποίηση πρέπει να είναι λιγότερα λεπτά πριν από το διάστημα μεταξύ δύο γευμάτων.",
            )
        return cleaned

class ChildProfileForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["birth_date"].disabled = True
        self.fields["birth_date"].help_text = "Κλειδωμένη ημερομηνία γέννησης: 27/06/2026."

        # Legacy generic target fields remain in the database only for backwards
        # compatibility. The UI now uses plan-specific targets exclusively.
        self.fields["target_with_maxijul_min_ml"].help_text = (
            "Συμπληρώνεται μόνο από συγκεκριμένη οδηγία της μεταβολικής ομάδας/παιδιάτρου."
        )
        self.fields["target_without_maxijul_min_ml"].help_text = (
            "Συμπληρώνεται μόνο αν έχει δοθεί συγκεκριμένος στόχος χωρίς Maxijul."
        )

    class Meta:
        model = ChildProfile
        fields = [
            "name",
            "full_name",
            "birth_date",
            "maxijul_plan_active",
            "planned_maxijul_scoops_per_feed",
            "target_with_maxijul_min_ml",
            "target_with_maxijul_max_ml",
            "target_without_maxijul_min_ml",
            "target_without_maxijul_max_ml",
            "feeding_target_note",
            "known_allergies",
            "maxijul_scoop_grams",
            "maxijul_kcal_per_100g",
            "maxijul_carbs_per_100g",
        ]
        widgets = {
            "birth_date": DateInput(),
            "planned_maxijul_scoops_per_feed": forms.NumberInput(
                attrs={"min": "0", "step": "0.25", "inputmode": "decimal"}
            ),
            "target_with_maxijul_min_ml": forms.NumberInput(
                attrs={"min": "0", "step": "1", "inputmode": "numeric"}
            ),
            "target_with_maxijul_max_ml": forms.NumberInput(
                attrs={"min": "0", "step": "1", "inputmode": "numeric"}
            ),
            "target_without_maxijul_min_ml": forms.NumberInput(
                attrs={"min": "0", "step": "1", "inputmode": "numeric"}
            ),
            "target_without_maxijul_max_ml": forms.NumberInput(
                attrs={"min": "0", "step": "1", "inputmode": "numeric"}
            ),
            "maxijul_scoop_grams": forms.NumberInput(
                attrs={"min": "0", "step": "0.01", "inputmode": "decimal"}
            ),
            "maxijul_kcal_per_100g": forms.NumberInput(
                attrs={"min": "0", "step": "0.1", "inputmode": "decimal"}
            ),
            "maxijul_carbs_per_100g": forms.NumberInput(
                attrs={"min": "0", "step": "0.1", "inputmode": "decimal"}
            ),
        }

    def clean(self):
        cleaned = super().clean()

        pairs = [
            (
                "target_with_maxijul_min_ml",
                "target_with_maxijul_max_ml",
            ),
            (
                "target_without_maxijul_min_ml",
                "target_without_maxijul_max_ml",
            ),
        ]

        for minimum_name, maximum_name in pairs:
            minimum = cleaned.get(minimum_name)
            maximum = cleaned.get(maximum_name)
            if minimum is not None and maximum is not None and minimum > maximum:
                self.add_error(
                    maximum_name,
                    "Το μέγιστο πρέπει να είναι ίσο ή μεγαλύτερο από το ελάχιστο.",
                )

        return cleaned
