import uuid
from django.db import models
from django.utils import timezone
from employees.models import Employees


class Conversation(models.Model):

    CONVERSATION_TYPES = [
        ("DIRECT", "Direct"),
        ("GROUP", "Group"),
    ]

    participants = models.ManyToManyField(
        Employees,
        through="ConversationParticipant",
        through_fields=("conversation", "employee"),
        related_name="conversations",
    )

    conversation_type = models.CharField(
        max_length=10,
        choices=CONVERSATION_TYPES,
        default="DIRECT",
        db_index=True,
    )

    group_name = models.CharField(
        max_length=100,
        blank=True,
        null=True,
    )

    group_image = models.ImageField(
        upload_to="chat/groups/",
        blank=True,
        null=True,
    )

    created_by = models.ForeignKey(
        Employees,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_chat_groups",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        if self.conversation_type == "GROUP":
            return self.group_name or f"Group {self.id}"
        return f"Conversation {self.id}"


class ConversationParticipant(models.Model):

    ROLE_CHOICES = [
        ("ADMIN", "Admin"),
        ("MEMBER", "Member"),
    ]

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="participant_details",
    )

    employee = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        db_column="employees_id",
        related_name="chat_participations",
    )

    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES,
        default="MEMBER",
    )

    is_archived = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    is_pinned = models.BooleanField(default=False)

    mute_until = models.DateTimeField(
        null=True,
        blank=True,
    )

    cleared_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    joined_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    left_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "chat_conversation_participants"

        unique_together = (("conversation", "employee"),)

    def __str__(self):
        return f"{self.employee.name} - Conversation {self.conversation_id}"


class Message(models.Model):

    STATUS_CHOICES = [
        ("SENT", "Sent"),
        ("DELIVERED", "Delivered"),
        ("READ", "Read"),
    ]

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )

    sender = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="sent_messages"
    )

    message = models.TextField(blank=True)

    # Reply to another message
    reply_to = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replies",
    )
    # Forward Message
    forwarded_from = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="forwarded_messages",
    )

    # Pin Message
    is_pinned = models.BooleanField(default=False)

    pinned_by = models.ForeignKey(
        Employees,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pinned_messages",
    )

    pinned_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    # Message Edit Tracking
    is_edited = models.BooleanField(default=False)

    edited_at = models.DateTimeField(null=True, blank=True)

    # Existing field - backward compatibility
    is_read = models.BooleanField(default=False)

    # Message delivery tracking
    status = models.CharField(
        max_length=12, choices=STATUS_CHOICES, default="SENT", db_index=True
    )

    delivered_at = models.DateTimeField(null=True, blank=True)

    read_at = models.DateTimeField(null=True, blank=True)

    # Delete for everyone
    is_deleted_for_everyone = models.BooleanField(default=False)

    deleted_at = models.DateTimeField(null=True, blank=True)

    def mark_as_delivered(self):
        if self.status == "SENT":
            self.status = "DELIVERED"
            self.delivered_at = timezone.now()
            self.save(update_fields=["status", "delivered_at"])

    def mark_as_read(self):
        if self.status != "READ":
            self.status = "READ"
            self.is_read = True
            self.read_at = timezone.now()

            if not self.delivered_at:
                self.delivered_at = self.read_at

            self.save(update_fields=["status", "is_read", "read_at", "delivered_at"])

    def __str__(self):
        return f"{self.sender.name}: {self.message[:30]}"


class MessageAttachment(models.Model):

    FILE_TYPE_CHOICES = [
        ("IMAGE", "Image"),
        ("VIDEO", "Video"),
        ("DOCUMENT", "Document"),
        ("AUDIO", "Audio"),
    ]

    message = models.ForeignKey(
        Message,
        on_delete=models.CASCADE,
        related_name="attachments",
    )

    file = models.FileField(upload_to="chat/attachments/")

    file_type = models.CharField(
        max_length=10,
        choices=FILE_TYPE_CHOICES,
    )

    original_filename = models.CharField(max_length=255)

    file_size = models.PositiveBigIntegerField(default=0)

    mime_type = models.CharField(max_length=100, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.original_filename


class MessageReadReceipt(models.Model):

    message = models.ForeignKey(
        Message,
        on_delete=models.CASCADE,
        related_name="read_receipts",
    )

    employee = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        related_name="message_read_receipts",
    )

    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "chat_message_read_receipts"

        constraints = [
            models.UniqueConstraint(
                fields=["message", "employee"],
                name="unique_message_read_receipt_per_employee",
            )
        ]

        ordering = ["read_at"]

    def __str__(self):
        return f"Message {self.message_id} read by " f"{self.employee.name}"


class MessageDeletion(models.Model):

    message = models.ForeignKey(
        Message, on_delete=models.CASCADE, related_name="hidden_for_users"
    )

    employee = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="hidden_chat_messages"
    )

    deleted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["message", "employee"],
                name="unique_message_deletion_per_employee",
            )
        ]

    def __str__(self):
        return f"Message {self.message.id} hidden by {self.employee.name}"


class MessageReaction(models.Model):

    REACTION_CHOICES = [
        ("❤️", "Heart"),
        ("😂", "Laugh"),
        ("👍", "Like"),
        ("😮", "Wow"),
        ("😢", "Sad"),
        ("🙏", "Thanks"),
        ("🔥", "Fire"),
        ("👏", "Clap"),
    ]

    message = models.ForeignKey(
        Message, on_delete=models.CASCADE, related_name="reactions"
    )

    employee = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="chat_reactions"
    )

    emoji = models.CharField(max_length=64)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["message", "employee"],
                name="unique_reaction_per_employee_per_message",
            )
        ]

    def __str__(self):
        return f"{self.employee.name} reacted {self.emoji} to Message {self.message.id}"


class BlockedUser(models.Model):
    blocker = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="blocked_users"
    )

    blocked = models.ForeignKey(
        Employees, on_delete=models.CASCADE, related_name="blocked_by_users"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["blocker", "blocked"], name="unique_blocked_user"
            )
        ]

    def __str__(self):
        return f"{self.blocker.name} blocked {self.blocked.name}"


class MutedConversation(models.Model):

    employee = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        related_name="muted_conversations",
    )

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="muted_by_users",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "conversation"],
                name="unique_muted_conversation_per_employee",
            )
        ]

    def __str__(self):
        return f"{self.employee.name} muted Conversation {self.conversation.id}"


class ChatActivity(models.Model):

    ACTION_CHOICES = [
        ("GROUP_CREATED", "Group Created"),
        ("MEMBER_ADDED", "Member Added"),
        ("MEMBER_REMOVED", "Member Removed"),
        ("MEMBER_LEFT", "Member Left"),
        ("ADMIN_PROMOTED", "Admin Promoted"),
        ("ADMIN_DEMOTED", "Admin Demoted"),
        ("GROUP_NAME_CHANGED", "Group Name Changed"),
        ("GROUP_IMAGE_CHANGED", "Group Image Changed"),
        ("USER_BLOCKED", "User Blocked"),
        ("USER_UNBLOCKED", "User Unblocked"),
    ]

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="activities",
    )

    actor = models.ForeignKey(
        Employees,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="performed_chat_activities",
    )

    target_user = models.ForeignKey(
        Employees,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="received_chat_activities",
    )

    action = models.CharField(
        max_length=30,
        choices=ACTION_CHOICES,
        db_index=True,
    )

    description = models.CharField(max_length=255)

    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )

    class Meta:
        db_table = "chat_activities"
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.action} - Conversation {self.conversation_id}"


class CallSession(models.Model):

    CALL_TYPES = [
        ("audio", "Audio"),
        ("video", "Video"),
    ]

    STATUS_CHOICES = [
        ("RINGING", "Ringing"),
        ("ACCEPTED", "Accepted"),
        ("REJECTED", "Rejected"),
        ("ENDED", "Ended"),
        ("CANCELLED", "Cancelled"),
        ("MISSED", "Missed"),
        ("BUSY", "Busy"),
        ("UNREACHABLE", "Unreachable"),
        ("FAILED", "Failed"),
    ]

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="call_sessions",
    )

    caller = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        related_name="outgoing_calls",
    )

    receiver = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        related_name="incoming_calls",
        null=True,
        blank=True,
    )

    call_type = models.CharField(
        max_length=10,
        choices=CALL_TYPES,
        default="audio",
    )

    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default="RINGING",
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    accepted_at = models.DateTimeField(null=True, blank=True)

    ended_at = models.DateTimeField(null=True, blank=True)

    duration = models.PositiveIntegerField(default=0)

    def __str__(self):
        if self.receiver:
            return (
                f"{self.call_type} call: " f"{self.caller.name} - {self.receiver.name}"
            )

        return (
            f"Group {self.call_type} call: "
            f"{self.conversation.group_name or self.conversation_id}"
        )


class CallParticipant(models.Model):

    STATUS_CHOICES = [
        ("INVITED", "Invited"),
        ("ACCEPTED", "Accepted"),
        ("REJECTED", "Rejected"),
        ("LEFT", "Left"),
        ("MISSED", "Missed"),
    ]

    call = models.ForeignKey(
        CallSession,
        on_delete=models.CASCADE,
        related_name="participants",
    )

    employee = models.ForeignKey(
        Employees,
        on_delete=models.CASCADE,
        related_name="call_participations",
    )

    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default="INVITED",
        db_index=True,
    )

    invited_at = models.DateTimeField(auto_now_add=True)

    joined_at = models.DateTimeField(null=True, blank=True)

    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["call", "employee"],
                name="unique_call_participant",
            )
        ]

    def __str__(self):
        return f"{self.employee.name} - Call {self.call_id} ({self.status})"
