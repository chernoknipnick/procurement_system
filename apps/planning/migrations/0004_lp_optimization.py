from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('planning', '0003_purchaseplan_external_1c_ref'),
    ]

    operations = [
        migrations.AddField(
            model_name='purchaseplan',
            name='budget',
            field=models.DecimalField('Бюджет закупки B (руб.)', max_digits=16,
                                       decimal_places=2, null=True, blank=True),
        ),
        migrations.AddField(
            model_name='purchaseplan',
            name='total_cost',
            field=models.DecimalField('Совокупные затраты по ЛП (руб.)', max_digits=16,
                                       decimal_places=2, null=True, blank=True),
        ),
        migrations.AddField(
            model_name='purchaseplan',
            name='lp_status',
            field=models.CharField('Статус решения ЛП', max_length=64, blank=True, default=''),
        ),
        migrations.AddField(
            model_name='purchaseplanitem',
            name='supplier_allocation',
            field=models.JSONField('Распределение объёма по поставщикам (ЛП)',
                                   default=list, blank=True),
        ),
        migrations.AddField(
            model_name='purchaseplanitem',
            name='shortage',
            field=models.DecimalField('Допущенный дефицит (ед.)', max_digits=14,
                                       decimal_places=4, default=0),
        ),
    ]
