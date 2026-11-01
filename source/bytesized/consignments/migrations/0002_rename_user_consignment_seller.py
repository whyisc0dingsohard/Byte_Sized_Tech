from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("consignments", "0001_initial"),
    ]

    operations = [
        migrations.RenameField(
            model_name="consignment",
            old_name="user",
            new_name="seller",
        ),
    ]
