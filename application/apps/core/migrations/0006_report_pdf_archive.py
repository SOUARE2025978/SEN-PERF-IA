from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0005_secourscompte')]
    operations = [
        migrations.AddField(model_name='report', name='pdf_archive', field=models.BinaryField(editable=False, null=True)),
    ]
