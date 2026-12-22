from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0007_retrait_automatisation_audit')]
    operations = [
        migrations.AddField(model_name='alert', name='code', field=models.CharField(blank=True, db_index=True, default='', max_length=60)),
        migrations.AddField(model_name='alert', name='detected_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='alert', name='resolved_at', field=models.DateTimeField(blank=True, null=True)),
    ]
