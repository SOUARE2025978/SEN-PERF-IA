from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('core', '0008_alert_detection')]
    operations = [
        migrations.AddField(model_name='importjob', name='sheet', field=models.CharField(blank=True, default='', max_length=120)),
        migrations.AddField(model_name='importjob', name='batch', field=models.CharField(blank=True, db_index=True, default='', max_length=40)),
        migrations.AddField(model_name='importjob', name='stage', field=models.CharField(blank=True, default='', max_length=30)),
        migrations.AddField(model_name='importjob', name='progress_done', field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name='importjob', name='progress_total', field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name='importjob', name='mode', field=models.CharField(blank=True, default='ajouter', max_length=20)),
        *[migrations.AddField(model_name=m, name='import_job', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='core.importjob')) for m in ('product', 'customer', 'sale', 'expense', 'stock')],
        migrations.CreateModel(
            name='ColumnAssociation',
            fields=[('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                    ('created_at', models.DateTimeField(auto_now_add=True)), ('updated_at', models.DateTimeField(auto_now=True)),
                    ('dataset_type', models.CharField(max_length=30)), ('field', models.CharField(max_length=40)),
                    ('header_slug', models.CharField(max_length=120)),
                    ('company', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='column_associations', to='core.company'))],
            options={'abstract': False},
        ),
        migrations.AddConstraint(model_name='columnassociation', constraint=models.UniqueConstraint(fields=('company', 'dataset_type', 'field'), name='uniq_column_association')),
    ]
