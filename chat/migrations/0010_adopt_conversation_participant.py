import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("chat", "0009_mutedconversation"),
        ("employees", "0015_payroll_check_in_address_payroll_check_in_at_and_more"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            # Actual database changes
            database_operations=[
                migrations.AddField(
                    model_name="conversation",
                    name="conversation_type",
                    field=models.CharField(
                        choices=[
                            ("DIRECT", "Direct"),
                            ("GROUP", "Group"),
                        ],
                        db_index=True,
                        default="DIRECT",
                        max_length=10,
                    ),
                ),
                migrations.AddField(
                    model_name="conversation",
                    name="created_by",
                    field=models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="created_chat_groups",
                        to="employees.employees",
                    ),
                ),
                migrations.AddField(
                    model_name="conversation",
                    name="group_image",
                    field=models.ImageField(
                        blank=True,
                        null=True,
                        upload_to="chat/groups/",
                    ),
                ),
                migrations.AddField(
                    model_name="conversation",
                    name="group_name",
                    field=models.CharField(
                        blank=True,
                        max_length=100,
                        null=True,
                    ),
                ),
                migrations.RunSQL(
                    sql="""
                        ALTER TABLE chat_conversation_participants
                        ADD COLUMN role VARCHAR(10) NOT NULL DEFAULT 'MEMBER',
                        ADD COLUMN is_archived BOOL NOT NULL DEFAULT 0,
                        ADD COLUMN is_pinned BOOL NOT NULL DEFAULT 0,
                        ADD COLUMN mute_until DATETIME(6) NULL,
                        ADD COLUMN cleared_at DATETIME(6) NULL,
                        ADD COLUMN joined_at DATETIME(6) NULL,
                        ADD COLUMN left_at DATETIME(6) NULL;
                    """,
                    reverse_sql="""
                        ALTER TABLE chat_conversation_participants
                        DROP COLUMN role,
                        DROP COLUMN is_archived,
                        DROP COLUMN is_pinned,
                        DROP COLUMN mute_until,
                        DROP COLUMN cleared_at,
                        DROP COLUMN joined_at,
                        DROP COLUMN left_at;
                    """,
                ),
                migrations.RunSQL(
                    sql="""
        UPDATE chat_conversation_participants cp
        INNER JOIN chat_conversation c
            ON cp.conversation_id = c.id
        SET cp.joined_at = c.created_at
        WHERE cp.joined_at IS NULL;
    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            # Django migration state changes
            state_operations=[
                migrations.AddField(
                    model_name="conversation",
                    name="conversation_type",
                    field=models.CharField(
                        choices=[
                            ("DIRECT", "Direct"),
                            ("GROUP", "Group"),
                        ],
                        db_index=True,
                        default="DIRECT",
                        max_length=10,
                    ),
                ),
                migrations.AddField(
                    model_name="conversation",
                    name="created_by",
                    field=models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="created_chat_groups",
                        to="employees.employees",
                    ),
                ),
                migrations.AddField(
                    model_name="conversation",
                    name="group_image",
                    field=models.ImageField(
                        blank=True,
                        null=True,
                        upload_to="chat/groups/",
                    ),
                ),
                migrations.AddField(
                    model_name="conversation",
                    name="group_name",
                    field=models.CharField(
                        blank=True,
                        max_length=100,
                        null=True,
                    ),
                ),
                migrations.CreateModel(
                    name="ConversationParticipant",
                    fields=[
                        (
                            "id",
                            models.BigAutoField(
                                auto_created=True,
                                primary_key=True,
                                serialize=False,
                                verbose_name="ID",
                            ),
                        ),
                        (
                            "role",
                            models.CharField(
                                choices=[
                                    ("ADMIN", "Admin"),
                                    ("MEMBER", "Member"),
                                ],
                                default="MEMBER",
                                max_length=10,
                            ),
                        ),
                        (
                            "is_archived",
                            models.BooleanField(default=False),
                        ),
                        (
                            "is_pinned",
                            models.BooleanField(default=False),
                        ),
                        (
                            "mute_until",
                            models.DateTimeField(blank=True, null=True),
                        ),
                        (
                            "cleared_at",
                            models.DateTimeField(blank=True, null=True),
                        ),
                        (
                            "joined_at",
                            models.DateTimeField(blank=True, null=True),
                        ),
                        (
                            "left_at",
                            models.DateTimeField(blank=True, null=True),
                        ),
                        (
                            "conversation",
                            models.ForeignKey(
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="participant_details",
                                to="chat.conversation",
                            ),
                        ),
                        (
                            "employee",
                            models.ForeignKey(
                                db_column="employees_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="chat_participations",
                                to="employees.employees",
                            ),
                        ),
                    ],
                    options={
                        "db_table": "chat_conversation_participants",
                        "unique_together": {("conversation", "employee")},
                    },
                ),
                migrations.AlterField(
                    model_name="conversation",
                    name="participants",
                    field=models.ManyToManyField(
                        related_name="conversations",
                        through="chat.ConversationParticipant",
                        through_fields=("conversation", "employee"),
                        to="employees.employees",
                    ),
                ),
            ],
        ),
    ]
