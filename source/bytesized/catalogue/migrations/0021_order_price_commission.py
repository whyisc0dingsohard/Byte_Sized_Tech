from decimal import Decimal

from django.db import migrations, models


def fill_existing_orders(apps, schema_editor):
    # orders made before this change take the item's current price, the best record we have of what was paid
    Order = apps.get_model("catalogue", "Order")
    for order in Order.objects.select_related("product__consignment"):
        consignment = order.product.consignment
        order.price = consignment.agreed_price or Decimal("0")
        order.commission = (order.price * consignment.commission_rate).quantize(Decimal("0.01"))
        order.save(update_fields=["price", "commission"])


class Migration(migrations.Migration):

    dependencies = [
        ("catalogue", "0020_alter_review_comment"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="price",
            field=models.DecimalField(decimal_places=2, max_digits=10, null=True),
        ),
        migrations.AddField(
            model_name="order",
            name="commission",
            field=models.DecimalField(decimal_places=2, max_digits=10, null=True),
        ),
        migrations.RunPython(fill_existing_orders, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="order",
            name="price",
            field=models.DecimalField(decimal_places=2, max_digits=10),
        ),
        migrations.AlterField(
            model_name="order",
            name="commission",
            field=models.DecimalField(decimal_places=2, max_digits=10),
        ),
    ]
