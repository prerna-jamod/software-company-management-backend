
from rest_framework import serializers
from employees.models import Employees

from .models import (
    Conversation,
    ConversationParticipant,
    Message,
    MessageAttachment,
    MessageReaction,
    MessageReadReceipt,
    MutedConversation,
)


class ChatUserSerializer(serializers.ModelSerializer):

    class Meta:
        model = Employees
        fields = [
            "id",
            "name",
            "email",
            "designation",
            "department",
            "profile_image",
        ]


# Return only currently active group participants
def get_active_participants(conversation):
    return ConversationParticipant.objects.filter(
        conversation=conversation,
        is_deleted=False,
        left_at__isnull=True,
    ).select_related("employee").order_by("joined_at")


class ConversationParticipantSerializer(serializers.ModelSerializer):

    employee = ChatUserSerializer(read_only=True)

    class Meta:
        model = ConversationParticipant
        fields = [
            "id",
            "employee",
            "role",
            "is_archived",
            "is_pinned",
            "mute_until",
            "cleared_at",
            "joined_at",
            "left_at",
        ]


class ConversationSerializer(serializers.ModelSerializer):

    participants = serializers.SerializerMethodField()
    participant_details = serializers.SerializerMethodField()

    created_by_name = serializers.CharField(
        source="created_by.name",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Conversation
        fields = [
            "id",
            "conversation_type",
            "group_name",
            "group_image",
            "created_by",
            "created_by_name",
            "participants",
            "participant_details",
            "created_at",
            "updated_at",
        ]

    def get_participants(self, obj):
        active_records = get_active_participants(obj)
        employees = [participant.employee for participant in active_records]

        return ChatUserSerializer(
            employees,
            many=True,
            context=self.context,
        ).data

    def get_participant_details(self, obj):
        active_records = get_active_participants(obj)

        return ConversationParticipantSerializer(
            active_records,
            many=True,
            context=self.context,
        ).data


class MessageReactionSerializer(serializers.ModelSerializer):

    employee_name = serializers.CharField(
        source="employee.name",
        read_only=True,
    )

    class Meta:
        model = MessageReaction
        fields = [
            "id",
            "employee",
            "employee_name",
            "emoji",
            "created_at",
        ]


class MessageReadReceiptSerializer(serializers.ModelSerializer):

    employee_name = serializers.CharField(
        source="employee.name",
        read_only=True,
    )

    class Meta:
        model = MessageReadReceipt
        fields = [
            "id",
            "employee",
            "employee_name",
            "read_at",
        ]


class RepliedMessageSerializer(serializers.ModelSerializer):

    sender_name = serializers.CharField(
        source="sender.name",
        read_only=True,
    )

    message = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = [
            "id",
            "sender",
            "sender_name",
            "message",
        ]

    def get_message(self, obj):
        if obj.is_deleted_for_everyone:
            return "This message was deleted"

        return obj.message
    

class MessageAttachmentSerializer(serializers.ModelSerializer):

    class Meta:
        model = MessageAttachment
        fields = [
            "id",
            "file",
            "file_type",
            "original_filename",
            "file_size",
            "mime_type",
            "created_at",
        ]
        read_only_fields = fields


class MessageSerializer(serializers.ModelSerializer):

    sender_name = serializers.CharField(
        source="sender.name",
        read_only=True,
    )

    reply_to = serializers.PrimaryKeyRelatedField(
        queryset=Message.objects.all(),
        required=False,
        allow_null=True,
    )

    reply_to_data = RepliedMessageSerializer(
        source="reply_to",
        read_only=True,
    )

    reactions = MessageReactionSerializer(
        many=True,
        read_only=True,
    )
    
    attachments = MessageAttachmentSerializer(
    many=True,
    read_only=True,
)

    read_receipts = serializers.SerializerMethodField()
    read_count = serializers.SerializerMethodField()
    recipient_count = serializers.SerializerMethodField()
    all_read = serializers.SerializerMethodField()

    message = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = [
            "id",
            "conversation",
            "sender",
            "sender_name",
            "message",
            "reply_to",
            "reply_to_data",
            "forwarded_from",
            "is_pinned",
            "pinned_by",
            "pinned_at",
            "reactions",
            "attachments",
            "read_receipts",
            "read_count",
            "recipient_count",
            "all_read",
            "created_at",
            "is_read",
            "status",
            "delivered_at",
            "read_at",
            "is_deleted_for_everyone",
            "deleted_at",
            "is_edited",
            "edited_at",
        ]

    def get_active_recipient_ids(self, obj):
        return list(
            ConversationParticipant.objects.filter(
                conversation=obj.conversation,
                is_deleted=False,
                left_at__isnull=True,
            )
            .exclude(employee_id=obj.sender_id)
            .values_list("employee_id", flat=True)
        )

    def get_read_receipts(self, obj):
        active_recipient_ids = self.get_active_recipient_ids(obj)

        receipts = (
            MessageReadReceipt.objects.filter(
                message=obj,
                employee_id__in=active_recipient_ids,
            )
            .select_related("employee")
            .order_by("read_at")
        )

        return MessageReadReceiptSerializer(
            receipts,
            many=True,
        ).data

    def get_read_count(self, obj):
        active_recipient_ids = self.get_active_recipient_ids(obj)

        return MessageReadReceipt.objects.filter(
            message=obj,
            employee_id__in=active_recipient_ids,
        ).values("employee_id").distinct().count()

    def get_recipient_count(self, obj):
        return len(self.get_active_recipient_ids(obj))

    def get_all_read(self, obj):
        recipient_count = self.get_recipient_count(obj)

        if recipient_count == 0:
            return False

        return self.get_read_count(obj) >= recipient_count

    def get_message(self, obj):
        if obj.is_deleted_for_everyone:
            return "This message was deleted"

        return obj.message


class MyConversationSerializer(serializers.ModelSerializer):

    participants = serializers.SerializerMethodField()
    participant_details = serializers.SerializerMethodField()

    created_by_name = serializers.CharField(
        source="created_by.name",
        read_only=True,
        allow_null=True,
    )

    last_message = serializers.SerializerMethodField()
    unread_count = serializers.SerializerMethodField()
    is_muted = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = [
            "id",
            "participants",
            "last_message",
            "unread_count",
            "is_muted",
            "created_at",
            "updated_at",
            "conversation_type",
            "group_name",
            "group_image",
            "created_by",
            "created_by_name",
            "participant_details",
        ]

    def get_participants(self, obj):
        active_records = get_active_participants(obj)
        employees = [participant.employee for participant in active_records]

        return ChatUserSerializer(
            employees,
            many=True,
            context=self.context,
        ).data

    def get_participant_details(self, obj):
        active_records = get_active_participants(obj)

        return ConversationParticipantSerializer(
            active_records,
            many=True,
            context=self.context,
        ).data

    def get_last_message(self, obj):
        request = self.context.get("request")
        messages = obj.messages.all()

        if request:
            employee = Employees.objects.filter(
                email__iexact=request.user.email
            ).first()

            if employee:
                messages = messages.exclude(
                    hidden_for_users__employee=employee
                )

        last_msg = messages.order_by("-created_at").first()

        if last_msg:
            return MessageSerializer(last_msg).data

        return None

    def get_unread_count(self, obj):
        request = self.context.get("request")

        if not request:
            return 0

        employee = Employees.objects.filter(
            email__iexact=request.user.email
        ).first()

        if not employee:
            return 0

        return (
            obj.messages.filter(is_read=False)
            .exclude(sender=employee)
            .exclude(hidden_for_users__employee=employee)
            .exclude(read_receipts__employee=employee)
            .distinct()
            .count()
        )

    def get_is_muted(self, obj):
        request = self.context.get("request")

        if not request:
            return False

        employee = Employees.objects.filter(
            email__iexact=request.user.email
        ).first()

        if not employee:
            return False

        return MutedConversation.objects.filter(
            employee=employee,
            conversation=obj,
        ).exists()


class ProfileUpdateSerializer(serializers.ModelSerializer):

    class Meta:
        model = Employees
        fields = [
            "id",
            "name",
            "email",
            "designation",
            "department",
            "profile_image",
        ]

        read_only_fields = [
            "id",
            "email",
        ]
