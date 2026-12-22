from django.db import migrations, models


def mark_seeded_companies(apps, schema_editor):
    Product = apps.get_model('core', 'Product')
    Company = apps.get_model('core', 'Company')
    ids = Product.objects.filter(sku='DEMO-000', name__startswith='Accessoires numériques — référence').values('company_id')
    Company.objects.filter(pk__in=ids).update(is_demo=True)


class Migration(migrations.Migration):
    dependencies = [('core', '0002_userpreference')]
    operations = [
        migrations.AddField(model_name='company', name='is_demo', field=models.BooleanField(default=False, editable=False)),
        migrations.RunPython(mark_seeded_companies, migrations.RunPython.noop),
    ]
