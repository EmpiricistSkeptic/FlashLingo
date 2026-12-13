from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0015_listensession"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE UNIQUE INDEX auth_user_email_upper_unique
                ON auth_user (UPPER(email))
                WHERE email IS NOT NULL AND email <> '';
            """,
            reverse_sql="""
                DROP INDEX IF EXISTS auth_user_email_upper_unique;
            """,
        ),
    ]