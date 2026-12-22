from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0006_report_pdf_archive')]
    operations = [
        migrations.DeleteModel(name='Workflow'),
        migrations.DeleteModel(name='AuditLog'),
        migrations.AlterField(
            model_name='company', name='size',
            field=models.CharField(blank=True, default='', max_length=50, verbose_name='Statut juridique'),
        ),
    ]
