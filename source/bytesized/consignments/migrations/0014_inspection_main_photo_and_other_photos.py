import consignments.models
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('consignments', '0013_alter_consignment_seller'),
    ]

    operations = [
        migrations.RenameField(
            model_name='inspection',
            old_name='photo_front',
            new_name='main_photo',
        ),
        migrations.RemoveField(model_name='inspection', name='photo_back'),
        migrations.RemoveField(model_name='inspection', name='photo_left'),
        migrations.RemoveField(model_name='inspection', name='photo_right'),
        migrations.RemoveField(model_name='inspection', name='photo_top'),
        migrations.RemoveField(model_name='inspection', name='photo_bottom'),
        migrations.CreateModel(
            name='InspectionPhoto',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('image', models.ImageField(upload_to=consignments.models.inspection_other_photo_path)),
                ('inspection', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='other_photos', to='consignments.inspection')),
            ],
        ),
    ]
