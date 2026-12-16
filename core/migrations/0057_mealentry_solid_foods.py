from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0056_private_20261110_labs_and_deactivate_hemafer"),
    ]
    operations = [
        migrations.AddField(
            model_name="mealentry",
            name="solid_foods",
            field=models.JSONField("Στερεές τροφές", default=list, blank=True),
        ),
    ]
