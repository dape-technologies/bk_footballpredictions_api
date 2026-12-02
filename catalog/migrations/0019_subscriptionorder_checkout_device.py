from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0018_payment_settlement_reconciliation")]

    operations = [
        migrations.AddField(
            model_name="subscriptionorder",
            name="checkout_device",
            field=models.CharField(default="unknown", max_length=12),
        ),
    ]
