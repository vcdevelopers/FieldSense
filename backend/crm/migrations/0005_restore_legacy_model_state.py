from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0004_verified_ownership"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.RemoveConstraint(
                    model_name="distributorlink",
                    name="crm_distributorlink_verified_owner",
                ),
                migrations.RemoveConstraint(
                    model_name="salestarget",
                    name="crm_salestarget_verified_owner",
                ),
                migrations.RemoveIndex(
                    model_name="distributorlink",
                    name="crm_distributorlink_scope_idx",
                ),
                migrations.RemoveIndex(
                    model_name="salestarget",
                    name="crm_salestarget_scope_idx",
                ),
                migrations.RemoveIndex(
                    model_name="territory",
                    name="crm_territory_scope_idx",
                ),
                migrations.RemoveField(model_name="customer", name="organization"),
                migrations.RemoveField(model_name="distributor", name="organization"),
                migrations.RemoveField(model_name="distributorlink", name="organization"),
                migrations.RemoveField(model_name="distributorlink", name="sales_employees"),
                migrations.RemoveField(model_name="distributorlink", name="sales_territory"),
                migrations.RemoveField(model_name="lead", name="organization"),
                migrations.RemoveField(model_name="salestarget", name="employee"),
                migrations.RemoveField(model_name="salestarget", name="organization"),
                migrations.RemoveField(model_name="salestarget", name="sales_territory"),
                migrations.RemoveField(model_name="territory", name="organization"),
                migrations.RemoveField(model_name="territory", name="sales_employee"),
                migrations.AlterField(
                    model_name="distributorlink",
                    name="distributorId",
                    field=models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to="crm.distributor",
                    ),
                ),
            ],
        ),
    ]
