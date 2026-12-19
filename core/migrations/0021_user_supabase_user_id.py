from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0020_incident_media_incident_media_content_type_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="supabase_user_id",
            field=models.UUIDField(blank=True, null=True, unique=True),
        ),
    ]
