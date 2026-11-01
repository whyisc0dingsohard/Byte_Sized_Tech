import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("consignments", "0006_pricingsetting"),
    ]

    operations = [
        migrations.AlterField(
            model_name="pricingsetting",
            name="commission_rate",
            field=models.DecimalField(
                decimal_places=3,
                default=0.15,
                max_digits=4,
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(1),
                ],
            ),
        ),
        migrations.AlterField(
            model_name="pricingsetting",
            name="listing_days",
            field=models.PositiveIntegerField(default=45),
        ),
        migrations.AlterField(
            model_name="pricingsetting",
            name="early_withdrawal_fee",
            field=models.DecimalField(
                decimal_places=3,
                default=0.15,
                max_digits=4,
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(1),
                ],
            ),
        ),
        migrations.AlterField(
            model_name="pricingsetting",
            name="storage_fee_per_week",
            field=models.PositiveIntegerField(default=5),
        ),
        migrations.AlterField(
            model_name="pricingsetting",
            name="return_days",
            field=models.PositiveIntegerField(default=7),
        ),
    ]
