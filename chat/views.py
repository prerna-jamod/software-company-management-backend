from django.utils import timezone

from rest_framework import status
from django.db import transaction
from django.db.models import Q
from rest_framework.decorators import api_view, permission_classes, parser_classes
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from employees.models import Employees
from chat.models import CallSession
from .models import (
    Conversation,
    ConversationParticipant,
    Message,
    MessageAttachment,
    MessageReadReceipt,
    MessageDeletion,
    BlockedUser,
    MutedConversation,
    ChatActivity,
)
from .models import MessageReaction

from .serializers import (
    ChatUserSerializer,
    ConversationSerializer,
    MessageSerializer,
    MyConversationSerializer,
    ProfileUpdateSerializer,
)


def create_chat_activity(
    conversation,
    actor,
    action,
    description,
    target_user=None,
):
    return ChatActivity.objects.create(
        conversation=conversation,
        actor=actor,
        target_user=target_user,
        action=action,
        description=description,
    )


def get_current_employee(request):

    print("========== CHAT DEBUG ==========")
    print("USER ID:", request.user.id)
    print("USER EMAIL:", request.user.email)

    employee = Employees.objects.filter(email__iexact=request.user.email).first()

    print("EMPLOYEE FOUND:", employee)

    print("================================")

    return employee


def is_blocked_between(current_employee, conversation):
    other_participants = conversation.participants.exclude(id=current_employee.id)

    return BlockedUser.objects.filter(
        Q(blocker=current_employee, blocked__in=other_participants)
        | Q(blocked=current_employee, blocker__in=other_participants)
    ).exists()


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def chat_users(request):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    employees = Employees.objects.exclude(id=current_employee.id).order_by("name")

    serializer = ChatUserSerializer(employees, many=True, context={"request": request})

    return Response(
        {
            "message": "Chat users fetched successfully",
            "total_users": employees.count(),
            "users": serializer.data,
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_conversation(request):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    receiver_id = request.data.get("receiver_id")

    if not receiver_id:
        return Response(
            {"message": "receiver_id is required"}, status=status.HTTP_400_BAD_REQUEST
        )

    receiver = Employees.objects.filter(id=receiver_id).first()

    if not receiver:
        return Response(
            {"message": "Receiver employee not found"}, status=status.HTTP_404_NOT_FOUND
        )

    if receiver.id == current_employee.id:
        return Response(
            {"message": "You cannot create a conversation with yourself"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if BlockedUser.objects.filter(
        Q(blocker=current_employee, blocked=receiver)
        | Q(blocker=receiver, blocked=current_employee)
    ).exists():
        return Response(
            {"message": "You cannot create a conversation with this user"},
            status=status.HTTP_403_FORBIDDEN,
        )

    conversation = (
        Conversation.objects.filter(
            conversation_type="DIRECT",
            is_deleted=False,
            participant_details__employee=current_employee,
            participant_details__left_at__isnull=True,
        )
        .filter(
            participant_details__employee=receiver,
            participant_details__left_at__isnull=True,
        )
        .distinct()
        .first()
    )

    if conversation:
        participant = ConversationParticipant.objects.filter(
            conversation=conversation,
            employee=current_employee,
        ).first()

        if participant and participant.is_deleted:
            participant.is_deleted = False
            participant.deleted_at = None
            participant.save(update_fields=["is_deleted", "deleted_at"])

        serializer = ConversationSerializer(
            conversation,
            context={"request": request},
        )

        return Response(
            {
                "message": "Existing conversation restored or already active",
                "conversation": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    conversation = Conversation.objects.create(conversation_type="DIRECT")
    conversation.participants.add(current_employee, receiver)

    serializer = ConversationSerializer(
        conversation,
        context={"request": request},
    )

    return Response(
        {
            "message": "Conversation created successfully",
            "conversation": serializer.data,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_group(request):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    group_name = request.data.get("group_name", "").strip()
    participant_ids = request.data.get("participant_ids", [])

    if not group_name:
        return Response(
            {"message": "Group name is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if isinstance(participant_ids, str):
        participant_ids = participant_ids.split(",")

    if not isinstance(participant_ids, (list, tuple)):
        return Response(
            {"message": "participant_ids must be a list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        participant_ids = list(
            dict.fromkeys(int(employee_id) for employee_id in participant_ids)
        )
    except (ValueError, TypeError):
        return Response(
            {"message": "Invalid participant IDs"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Remove creator if included in selected IDs
    participant_ids = [
        employee_id
        for employee_id in participant_ids
        if employee_id != current_employee.id
    ]

    if not participant_ids:
        return Response(
            {"message": "Select at least one other employee"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    employees = Employees.objects.filter(id__in=participant_ids)

    if employees.count() != len(participant_ids):
        return Response(
            {"message": "One or more employees were not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        with transaction.atomic():

            conversation = Conversation.objects.create(
                conversation_type="GROUP",
                group_name=group_name,
                group_image=request.FILES.get("group_image"),
                created_by=current_employee,
            )

            now = timezone.now()

            participants = [
                ConversationParticipant(
                    conversation=conversation,
                    employee=current_employee,
                    role="ADMIN",
                    joined_at=now,
                )
            ]

            create_chat_activity(
                conversation=conversation,
                actor=current_employee,
                action="GROUP_CREATED",
                description=f"{current_employee.name} created this group",
            )

            for employee in employees:
                participants.append(
                    ConversationParticipant(
                        conversation=conversation,
                        employee=employee,
                        role="MEMBER",
                        joined_at=now,
                    )
                )

            ConversationParticipant.objects.bulk_create(participants)

        serializer = ConversationSerializer(
            conversation,
            context={"request": request},
        )

        return Response(
            {
                "message": "Group created successfully",
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    except Exception as e:
        return Response(
            {"message": "Group creation failed", "error": str(e)},
            status=status.HTTP_400_BAD_REQUEST,
        )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def manage_group_participants(request, conversation_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    conversation = Conversation.objects.filter(
        id=conversation_id,
        conversation_type="GROUP",
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Group not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_admin = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        role="ADMIN",
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_admin:
        return Response(
            {"message": "Only group admins can manage participants"},
            status=status.HTTP_403_FORBIDDEN,
        )

    action = request.data.get("action")
    participant_ids = request.data.get("participant_ids")

    if action not in ["add", "remove"]:
        return Response(
            {"message": "action must be either 'add' or 'remove'"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not isinstance(participant_ids, list) or not participant_ids:
        return Response(
            {"message": "participant_ids must be a non-empty list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        participant_ids = list(
            dict.fromkeys(int(employee_id) for employee_id in participant_ids)
        )
    except (ValueError, TypeError):
        return Response(
            {"message": "Invalid participant IDs"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if action == "remove" and current_employee.id in participant_ids:
        return Response(
            {"message": "Admin cannot remove themselves using this API"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    employees = Employees.objects.filter(id__in=participant_ids)

    if employees.count() != len(participant_ids):
        return Response(
            {"message": "One or more employees were not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    added = []
    already_active = []
    removed = []
    not_in_group = []

    now = timezone.now()

    with transaction.atomic():

        for employee in employees:

            participant = ConversationParticipant.objects.filter(
                conversation=conversation,
                employee=employee,
            ).first()

            if action == "add":

                if participant:

                    if participant.left_at is None and not participant.is_deleted:
                        already_active.append(employee.id)
                        continue

                    participant.left_at = None
                    participant.joined_at = now
                    participant.role = "MEMBER"
                    participant.is_deleted = False
                    participant.deleted_at = None

                    participant.save(
                        update_fields=[
                            "left_at",
                            "joined_at",
                            "role",
                            "is_deleted",
                            "deleted_at",
                        ]
                    )

                else:
                    ConversationParticipant.objects.create(
                        conversation=conversation,
                        employee=employee,
                        role="MEMBER",
                        joined_at=now,
                    )

                create_chat_activity(
                    conversation=conversation,
                    actor=current_employee,
                    target_user=employee,
                    action="MEMBER_ADDED",
                    description=f"{current_employee.name} added {employee.name}",
                )

                added.append(employee.id)

            elif action == "remove":

                if (
                    not participant
                    or participant.left_at is not None
                    or participant.is_deleted
                ):
                    not_in_group.append(employee.id)
                    continue

                participant.left_at = now
                participant.save(update_fields=["left_at"])

                create_chat_activity(
                    conversation=conversation,
                    actor=current_employee,
                    target_user=employee,
                    action="MEMBER_REMOVED",
                    description=f"{current_employee.name} removed {employee.name}",
                )

                removed.append(employee.id)

    return Response(
        {
            "message": (
                "Participants added successfully"
                if action == "add"
                else "Participants removed successfully"
            ),
            "conversation_id": conversation.id,
            "action": action,
            "added_participants": added,
            "already_active": already_active,
            "removed_participants": removed,
            "not_in_group": not_in_group,
            "added_count": len(added),
            "removed_count": len(removed),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def change_group_role(request, conversation_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    conversation = Conversation.objects.filter(
        id=conversation_id,
        conversation_type="GROUP",
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Group not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_admin = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        role="ADMIN",
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_admin:
        return Response(
            {"message": "Only group admins can change participant roles"},
            status=status.HTTP_403_FORBIDDEN,
        )

    employee_id = request.data.get("employee_id")
    new_role = request.data.get("role")

    if not employee_id or new_role not in ["ADMIN", "MEMBER"]:
        return Response(
            {"message": "Valid employee_id and role (ADMIN/MEMBER) are required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee_id=employee_id,
        is_deleted=False,
        left_at__isnull=True,
    ).first()

    if not participant:
        return Response(
            {"message": "Active group participant not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if participant.role == new_role:
        participant.save(update_fields=["role"])

    if new_role == "ADMIN":
        activity_action = "ADMIN_PROMOTED"
        activity_description = (
            f"{current_employee.name} made " f"{participant.employee.name} an admin"
        )
    else:
        activity_action = "ADMIN_DEMOTED"
        activity_description = (
            f"{current_employee.name} removed " f"{participant.employee.name} as admin"
        )

    create_chat_activity(
        conversation=conversation,
        actor=current_employee,
        target_user=participant.employee,
        action=activity_action,
        description=activity_description,
    )

    return Response(
        {
            "message": (
                "Participant promoted to admin successfully"
                if new_role == "ADMIN"
                else "Admin demoted to member successfully"
            ),
            "conversation_id": conversation.id,
            "employee_id": participant.employee_id,
            "role": participant.role,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def leave_group(request, conversation_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    conversation = Conversation.objects.filter(
        id=conversation_id,
        conversation_type="GROUP",
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Group not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
    ).first()

    if not participant:
        return Response(
            {"message": "You are not an active participant of this group"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if participant.role == "ADMIN":
        other_admin_exists = (
            ConversationParticipant.objects.filter(
                conversation=conversation,
                role="ADMIN",
                left_at__isnull=True,
            )
            .exclude(employee=current_employee)
            .exists()
        )

        if not other_admin_exists:
            return Response(
                {"message": "Promote another member to admin before leaving the group"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    participant.left_at = timezone.now()
    participant.save(update_fields=["left_at"])

    create_chat_activity(
        conversation=conversation,
        actor=current_employee,
        action="MEMBER_LEFT",
        description=f"{current_employee.name} left the group",
    )

    return Response(
        {
            "message": "You left the group successfully",
            "conversation_id": conversation.id,
            "employee_id": current_employee.id,
            "left_at": participant.left_at,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def update_group_details(request, conversation_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    conversation = Conversation.objects.filter(
        id=conversation_id,
        conversation_type="GROUP",
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Group not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_admin = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        role="ADMIN",
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_admin:
        return Response(
            {"message": "Only group admins can update group details"},
            status=status.HTTP_403_FORBIDDEN,
        )
    old_group_name = conversation.group_name
    group_name = request.data.get("group_name")

    if group_name is not None:
        if not isinstance(group_name, str) or not group_name.strip():
            return Response(
                {"message": "Group name cannot be empty"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        conversation.group_name = group_name.strip()

    group_image = request.FILES.get("group_image")

    if group_image:
        conversation.group_image = group_image

    if group_name is None and group_image is None:
        return Response(
            {"message": "Provide group_name or group_image to update"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    conversation.save()

    if group_name is not None and old_group_name != conversation.group_name:
        create_chat_activity(
            conversation=conversation,
            actor=current_employee,
            action="GROUP_NAME_CHANGED",
            description=(
                f"{current_employee.name} changed the group name "
                f"to {conversation.group_name}"
            ),
        )

    if group_image:
        create_chat_activity(
            conversation=conversation,
            actor=current_employee,
            action="GROUP_IMAGE_CHANGED",
            description=f"{current_employee.name} changed the group icon",
        )
    serializer = ConversationSerializer(
        conversation,
        context={"request": request},
    )

    return Response(
        {
            "message": "Group details updated successfully",
            "data": serializer.data,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_group(request, conversation_id):
    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    try:
        conversation = Conversation.objects.get(
            id=conversation_id, conversation_type="GROUP", is_deleted=False
        )
    except Conversation.DoesNotExist:
        return Response(
            {"message": "Group not found"}, status=status.HTTP_404_NOT_FOUND
        )

    participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
        role="ADMIN",
    ).first()

    if not participant:
        return Response(
            {"message": "Only active group admins can delete the group"},
            status=status.HTTP_403_FORBIDDEN,
        )

    conversation.is_deleted = True
    conversation.deleted_at = timezone.now()
    conversation.save(update_fields=["is_deleted", "deleted_at", "updated_at"])

    return Response(
        {"message": "Group deleted successfully", "conversation_id": conversation.id},
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def send_message(request):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    conversation_id = request.data.get("conversation_id")
    message_text = request.data.get("message", "")
    reply_to_id = request.data.get("reply_to")
    uploaded_files = request.FILES.getlist("attachments")

    if not isinstance(message_text, str):
        return Response(
            {"message": "Message must be text"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    message_text = message_text.strip()

    if not conversation_id:
        return Response(
            {"message": "conversation_id is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Text or at least one attachment is required
    if not message_text and not uploaded_files:
        return Response(
            {"message": "Message or attachment is required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    conversation = Conversation.objects.filter(
        id=conversation_id,
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_active_participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_active_participant:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if is_blocked_between(current_employee, conversation):
        return Response(
            {
                "message": (
                    "You cannot send messages in this conversation "
                    "because one user has blocked the other"
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    # Validate reply message
    reply_to = None

    if reply_to_id is not None:
        reply_to = Message.objects.filter(
            id=reply_to_id,
            conversation=conversation,
            is_deleted_for_everyone=False,
        ).first()

        if not reply_to:
            return Response(
                {"message": "Reply message not found in this conversation"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    try:
        with transaction.atomic():

            new_message = Message.objects.create(
                conversation=conversation,
                sender=current_employee,
                message=message_text,
                reply_to=reply_to,
            )

            # Save uploaded attachments

        # Save uploaded attachments
        for uploaded_file in uploaded_files:

            mime_type = uploaded_file.content_type or ""
            file_extension = uploaded_file.name.rsplit(".", 1)[-1].lower()

            if mime_type.startswith("image/") or file_extension == "gif":
                file_type = "IMAGE"

            elif mime_type.startswith("video/"):
                file_type = "VIDEO"

            elif mime_type.startswith("audio/") or file_extension in [
                "mp3",
                "wav",
                "ogg",
                "oga",
                "opus",
                "webm",
                "m4a",
                "aac",
                "mp4",
            ]:
                file_type = "AUDIO"

            else:
                file_type = "DOCUMENT"

            MessageAttachment.objects.create(
                message=new_message,
                file=uploaded_file,
                file_type=file_type,
                original_filename=uploaded_file.name,
                file_size=uploaded_file.size,
                mime_type=mime_type,
            )

            conversation.save()

        serializer = MessageSerializer(
            new_message,
            context={"request": request},
        )

        return Response(
            {
                "message": "Message sent successfully",
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    except Exception as e:
        return Response(
            {
                "message": "Message sending failed",
                "error": str(e),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def conversation_messages(request, conversation_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    conversation = Conversation.objects.filter(
        id=conversation_id, is_deleted=False
    ).first()

    if not conversation:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_active_participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_active_participant:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if not conversation:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    other_participants = conversation.participants.exclude(id=current_employee.id)

    # Check whether current user blocked the other user
    blocked_by_me = BlockedUser.objects.filter(
        blocker=current_employee,
        blocked__in=other_participants,
    ).exists()

    # Check whether the other user blocked current user
    blocked_by_other = BlockedUser.objects.filter(
        blocked=current_employee,
        blocker__in=other_participants,
    ).exists()

    is_blocked = blocked_by_me or blocked_by_other

    # Mark messages as delivered only when nobody has blocked anyone
    if not is_blocked:
        now = timezone.now()

        Message.objects.filter(
            conversation=conversation,
            is_read=False,
            status="SENT",
        ).exclude(sender=current_employee).update(
            status="DELIVERED",
            delivered_at=now,
        )

    # Keep old messages visible even when blocked
    messages = (
        Message.objects.filter(conversation=conversation)
        .exclude(hidden_for_users__employee=current_employee)
        .order_by("created_at")
    )

    serializer = MessageSerializer(messages, many=True)
    activities = (
        ChatActivity.objects.filter(conversation=conversation)
        .select_related("actor", "target_user")
        .order_by("created_at", "id")
    )

    activities_data = [
        {
            "id": activity.id,
            "action": activity.action,
            "description": activity.description,
            "actor_id": activity.actor_id,
            "actor_name": (activity.actor.name if activity.actor else None),
            "target_user_id": activity.target_user_id,
            "target_user_name": (
                activity.target_user.name if activity.target_user else None
            ),
            "created_at": activity.created_at.isoformat(),
        }
        for activity in activities
    ]

    # Fetch voice and video call history
    call_sessions = (
        CallSession.objects.filter(conversation=conversation)
        .select_related("caller", "receiver")
        .order_by("created_at", "id")
    )

    calls_data = [
        {
            "id": str(call.id),
            "type": "CALL",
            "call_type": call.call_type,
            "status": call.status,
            "caller_id": call.caller_id,
            "caller_name": call.caller.name,
            "receiver_id": call.receiver_id,
            "receiver_name": (call.receiver.name if call.receiver else None),
            "is_group_call": call.receiver_id is None,
            "is_outgoing": call.caller_id == current_employee.id,
            "created_at": call.created_at.isoformat(),
            "accepted_at": (call.accepted_at.isoformat() if call.accepted_at else None),
            "ended_at": (call.ended_at.isoformat() if call.ended_at else None),
            "duration": call.duration,
        }
        for call in call_sessions
    ]

    return Response(
        {
            "message": "Messages fetched successfully",
            "conversation_id": conversation.id,
            "total_messages": messages.count(),
            "is_blocked": is_blocked,
            "blocked_by_me": blocked_by_me,
            "blocked_by_other": blocked_by_other,
            "messages": serializer.data,
            "activities": activities_data,
            "calls": calls_data,
            "total_calls": len(calls_data),
            "total_activities": len(activities_data),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mark_messages_read(request, conversation_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    conversation = Conversation.objects.filter(
        id=conversation_id,
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_active_participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_active_participant:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if is_blocked_between(current_employee, conversation):
        return Response(
            {
                "message": (
                    "You cannot access this conversation because "
                    "one user has blocked the other"
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    # Get all active recipients except the message sender.
    active_participant_ids = list(
        ConversationParticipant.objects.filter(
            conversation=conversation,
            is_deleted=False,
            left_at__isnull=True,
        ).values_list("employee_id", flat=True)
    )

    updated_count = 0

    # Important: Do not filter by is_read=False.
    # Other group members may have already read the message.
    messages = (
        Message.objects.filter(conversation=conversation)
        .exclude(sender=current_employee)
        .exclude(hidden_for_users__employee=current_employee)
        .distinct()
    )

    for message in messages:

        # Create an individual receipt for this employee.
        receipt, created = MessageReadReceipt.objects.get_or_create(
            message=message,
            employee=current_employee,
        )

        if created:
            updated_count += 1

        # Active recipients of this particular message.
        recipient_ids = [
            employee_id
            for employee_id in active_participant_ids
            if employee_id != message.sender_id
        ]

        if not recipient_ids:
            continue

        # Check how many recipients have read this message.
        read_count = (
            MessageReadReceipt.objects.filter(
                message=message,
                employee_id__in=recipient_ids,
            )
            .values("employee_id")
            .distinct()
            .count()
        )

        # Update legacy message status only when everyone has read.
        if read_count >= len(recipient_ids):

            if not message.is_read or message.status != "READ":
                now = timezone.now()

                message.is_read = True
                message.status = "READ"
                message.read_at = now

                if not message.delivered_at:
                    message.delivered_at = now

                message.save(
                    update_fields=[
                        "is_read",
                        "status",
                        "read_at",
                        "delivered_at",
                    ]
                )

    return Response(
        {
            "message": "Messages marked as read successfully",
            "conversation_id": conversation.id,
            "updated_messages": updated_count,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_conversations(request):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    # Fetch only active, non-deleted conversations
    active_conversation_ids = ConversationParticipant.objects.filter(
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
        conversation__is_deleted=False,
    ).values_list("conversation_id", flat=True)

    conversations = Conversation.objects.filter(
        id__in=active_conversation_ids,
        is_deleted=False,
    ).order_by("-updated_at")

    serializer = MyConversationSerializer(
        conversations,
        many=True,
        context={"request": request},
    )

    return Response(
        {
            "message": "Conversations fetched successfully",
            "total_conversations": conversations.count(),
            "conversations": serializer.data,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_message(request, message_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    delete_type = request.data.get("delete_type")

    if delete_type not in ["for_me", "for_everyone"]:
        return Response(
            {"message": "delete_type must be either 'for_me' or 'for_everyone'"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    message = Message.objects.filter(
        id=message_id,
        conversation__is_deleted=False,
        conversation__participant_details__employee=current_employee,
        conversation__participant_details__is_deleted=False,
        conversation__participant_details__left_at__isnull=True,
    ).first()

    if not message:
        return Response(
            {"message": "Message not found"}, status=status.HTTP_404_NOT_FOUND
        )

    # Delete for Everyone
    if delete_type == "for_everyone":

        if message.sender_id != current_employee.id:
            return Response(
                {"message": "You can only delete your own messages for everyone"},
                status=status.HTTP_403_FORBIDDEN,
            )

        if message.is_deleted_for_everyone:
            return Response(
                {"message": "Message is already deleted"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        message.is_deleted_for_everyone = True
        message.deleted_at = timezone.now()

        message.save(update_fields=["is_deleted_for_everyone", "deleted_at"])

        return Response(
            {
                "message": "Message deleted for everyone successfully",
                "message_id": message.id,
                "delete_type": "for_everyone",
            },
            status=status.HTTP_200_OK,
        )

    # Delete for Me
    if message.is_deleted_for_everyone:
        return Response(
            {"message": "Message is already deleted for everyone"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    MessageDeletion.objects.get_or_create(message=message, employee=current_employee)

    return Response(
        {
            "message": "Message deleted for you successfully",
            "message_id": message.id,
            "delete_type": "for_me",
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_delete_messages(request):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    message_ids = request.data.get("message_ids")
    delete_type = request.data.get("delete_type")

    if not isinstance(message_ids, list) or not message_ids:
        return Response(
            {"message": "message_ids must be a non-empty list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if delete_type not in ["for_me", "for_everyone"]:
        return Response(
            {"message": "Invalid delete_type"}, status=status.HTTP_400_BAD_REQUEST
        )

    messages = Message.objects.filter(
        id__in=message_ids,
        conversation__is_deleted=False,
        conversation__participant_details__employee=current_employee,
        conversation__participant_details__is_deleted=False,
        conversation__participant_details__left_at__isnull=True,
    ).distinct()

    if messages.count() != len(set(message_ids)):
        return Response(
            {"message": "One or more messages were not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if delete_type == "for_everyone":

        if messages.exclude(sender=current_employee).exists():
            return Response(
                {"message": "You can only delete your own messages for everyone"},
                status=status.HTTP_403_FORBIDDEN,
            )

        messages.update(is_deleted_for_everyone=True, deleted_at=timezone.now())

    else:

        active_messages = messages.filter(is_deleted_for_everyone=False)

        MessageDeletion.objects.bulk_create(
            [
                MessageDeletion(message=message, employee=current_employee)
                for message in active_messages
            ],
            ignore_conflicts=True,
        )

    return Response(
        {
            "message": "Messages deleted successfully",
            "deleted_count": len(message_ids),
            "delete_type": delete_type,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_delete_conversations(request):
    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    conversation_ids = request.data.get("conversation_ids")

    if not isinstance(conversation_ids, list) or not conversation_ids:
        return Response(
            {"message": "conversation_ids must be a non-empty list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        conversation_ids = list(set(int(cid) for cid in conversation_ids))
    except (ValueError, TypeError):
        return Response(
            {"message": "Invalid conversation ID"}, status=status.HTTP_400_BAD_REQUEST
        )

    with transaction.atomic():
        participant_records = ConversationParticipant.objects.filter(
            employee=current_employee,
            conversation_id__in=conversation_ids,
            is_deleted=False,
            left_at__isnull=True,
            conversation__is_deleted=False,
        )

        deleted_ids = list(
            participant_records.values_list("conversation_id", flat=True)
        )

        participant_records.update(is_deleted=True, deleted_at=timezone.now())

    return Response(
        {
            "message": "Chats deleted successfully for you",
            "deleted_conversation_ids": deleted_ids,
            "deleted_count": len(deleted_ids),
            "not_found_or_already_deleted": [
                cid for cid in conversation_ids if cid not in deleted_ids
            ],
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def clear_chat(request, conversation_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    conversation = Conversation.objects.filter(
        id=conversation_id,
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_active_participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_active_participant:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    # Get messages not already hidden for current employee
    messages = Message.objects.filter(conversation=conversation).exclude(
        hidden_for_users__employee=current_employee
    )

    message_ids = list(messages.values_list("id", flat=True))

    # Hide messages only for current employee
    MessageDeletion.objects.bulk_create(
        [
            MessageDeletion(message_id=message_id, employee=current_employee)
            for message_id in message_ids
        ],
        ignore_conflicts=True,
    )

    return Response(
        {
            "message": "Chat cleared successfully",
            "conversation_id": conversation.id,
            "cleared_messages": len(message_ids),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def edit_message(request, message_id):
    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    message_text = request.data.get("message")

    if not isinstance(message_text, str) or not message_text.strip():
        return Response(
            {"message": "Message cannot be empty"}, status=status.HTTP_400_BAD_REQUEST
        )

    message = Message.objects.filter(
        id=message_id,
        sender=current_employee,
        conversation__is_deleted=False,
        conversation__participant_details__employee=current_employee,
        conversation__participant_details__is_deleted=False,
        conversation__participant_details__left_at__isnull=True,
    ).first()

    if not message:
        return Response(
            {"message": "Message not found or you cannot edit this message"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if message.is_deleted_for_everyone:
        return Response(
            {"message": "Deleted messages cannot be edited"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    message.message = message_text.strip()
    message.is_edited = True
    message.edited_at = timezone.now()

    message.save(update_fields=["message", "is_edited", "edited_at"])

    return Response(
        {
            "message": "Message updated successfully",
            "data": MessageSerializer(message).data,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def forward_message(request):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    message_id = request.data.get("message_id")
    conversation_id = request.data.get("conversation_id")

    if not message_id or not conversation_id:
        return Response(
            {"message": "message_id and conversation_id are required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Find original message
    original_message = (
        Message.objects.filter(
            id=message_id,
            conversation__is_deleted=False,
            conversation__participant_details__employee=current_employee,
            conversation__participant_details__is_deleted=False,
            conversation__participant_details__left_at__isnull=True,
        )
        .exclude(hidden_for_users__employee=current_employee)
        .first()
    )

    if not original_message:
        return Response(
            {"message": "Original message not found"}, status=status.HTTP_404_NOT_FOUND
        )

    if original_message.is_deleted_for_everyone:
        return Response(
            {"message": "Deleted messages cannot be forwarded"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Find destination conversation
    conversation = Conversation.objects.filter(
        id=conversation_id,
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Destination conversation not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_active_participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_active_participant:
        return Response(
            {"message": "Destination conversation not found"},
            status=status.HTTP_404_NOT_FOUND,
        )
    if not conversation:
        return Response(
            {"message": "Destination conversation not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if is_blocked_between(current_employee, conversation):
        return Response(
            {
                "message": "You cannot forward messages to this conversation because one user has blocked the other"
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    # Create forwarded message
    forwarded_message = Message.objects.create(
        conversation=conversation,
        sender=current_employee,
        message=original_message.message,
        forwarded_from=original_message,
    )

    conversation.save()

    return Response(
        {
            "message": "Message forwarded successfully",
            "data": MessageSerializer(forwarded_message).data,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def pin_message(request, message_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    is_pinned = request.data.get("is_pinned")

    if not isinstance(is_pinned, bool):
        return Response(
            {"message": "is_pinned must be true or false"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    message = Message.objects.filter(
        id=message_id,
        conversation__is_deleted=False,
        conversation__participant_details__employee=current_employee,
        conversation__participant_details__is_deleted=False,
        conversation__participant_details__left_at__isnull=True,
    ).first()

    if not message:
        return Response(
            {"message": "Message not found"}, status=status.HTTP_404_NOT_FOUND
        )

    if message.is_deleted_for_everyone:
        return Response(
            {"message": "Deleted messages cannot be pinned"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Maximum 3 pinned messages per conversation
    if is_pinned and not message.is_pinned:

        pinned_count = Message.objects.filter(
            conversation=message.conversation, is_pinned=True
        ).count()

        if pinned_count >= 3:
            return Response(
                {
                    "message": "Maximum 3 messages can be pinned in a conversation.",
                    "pinned_count": pinned_count,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    message.is_pinned = is_pinned

    if is_pinned:
        message.pinned_by = current_employee
        message.pinned_at = timezone.now()
    else:
        message.pinned_by = None
        message.pinned_at = None

    message.save(update_fields=["is_pinned", "pinned_by", "pinned_at"])

    return Response(
        {
            "message": (
                "Message pinned successfully"
                if is_pinned
                else "Message unpinned successfully"
            ),
            "data": MessageSerializer(message).data,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated])
def message_reaction(request, message_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"}, status=status.HTTP_404_NOT_FOUND
        )

    message = Message.objects.filter(
        id=message_id,
        conversation__is_deleted=False,
        conversation__participant_details__employee=current_employee,
        conversation__participant_details__is_deleted=False,
        conversation__participant_details__left_at__isnull=True,
    ).first()

    if not message:
        return Response(
            {"message": "Message not found"}, status=status.HTTP_404_NOT_FOUND
        )

    if message.is_deleted_for_everyone:
        return Response(
            {"message": "Deleted messages cannot be reacted to"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    reaction = MessageReaction.objects.filter(
        message=message, employee=current_employee
    ).first()

    # Remove reaction
    if request.method == "DELETE":
        if reaction:
            reaction.delete()

        return Response({"message": "Reaction removed successfully"})

    # Add or update reaction
    emoji = request.data.get("emoji")

    if not isinstance(emoji, str) or not emoji.strip() or len(emoji) > 64:
        return Response(
            {"message": "Invalid emoji"},
            status=status.HTTP_400_BAD_REQUEST,
    )

    reaction, created = MessageReaction.objects.update_or_create(
        message=message, employee=current_employee, defaults={"emoji": emoji}
    )

    return Response(
        {
            "message": (
                "Reaction added successfully"
                if created
                else "Reaction updated successfully"
            ),
            "data": {
                "id": reaction.id,
                "message_id": message.id,
                "employee_id": current_employee.id,
                "emoji": reaction.emoji,
            },
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsAuthenticated])
def manage_blocked_users(request, employee_id=None):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    # GET: Fetch blocked users
    if request.method == "GET":

        blocked_records = (
            BlockedUser.objects.filter(blocker=current_employee)
            .select_related("blocked")
            .order_by("-created_at")
        )

        blocked_users_data = [
            {
                "id": record.blocked.id,
                "name": record.blocked.name,
                "email": record.blocked.email,
            }
            for record in blocked_records
        ]

        return Response(
            {
                "message": "Blocked users fetched successfully",
                "total_blocked_users": len(blocked_users_data),
                "blocked_users": blocked_users_data,
            },
            status=status.HTTP_200_OK,
        )

    # POST: Block user
    if request.method == "POST":

        employee_id = request.data.get("employee_id")

        if not employee_id:
            return Response(
                {"message": "employee_id is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        employee = Employees.objects.filter(id=employee_id).first()

        if not employee:
            return Response(
                {"message": "Employee not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        if employee.id == current_employee.id:
            return Response(
                {"message": "You cannot block yourself"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        blocked, created = BlockedUser.objects.get_or_create(
            blocker=current_employee,
            blocked=employee,
        )

        return Response(
            {
                "message": (
                    "User blocked successfully"
                    if created
                    else "User is already blocked"
                ),
                "blocked_user": {
                    "id": employee.id,
                    "name": employee.name,
                    "email": employee.email,
                },
            },
            status=(status.HTTP_201_CREATED if created else status.HTTP_200_OK),
        )

    # DELETE: Unblock user
    if request.method == "DELETE":

        if not employee_id:
            return Response(
                {"message": "employee_id is required in URL"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        blocked_user = BlockedUser.objects.filter(
            blocker=current_employee,
            blocked_id=employee_id,
        ).first()

        if not blocked_user:
            return Response(
                {"message": "User is not in your blocked list"},
                status=status.HTTP_404_NOT_FOUND,
            )

        blocked_user.delete()

        return Response(
            {"message": "User unblocked successfully"},
            status=status.HTTP_200_OK,
        )


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def my_profile(request):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    # GET: Fetch current employee profile
    if request.method == "GET":
        serializer = ProfileUpdateSerializer(
            current_employee,
            context={"request": request},
        )

        return Response(
            {
                "message": "Profile fetched successfully",
                "profile": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    # PATCH: Update current employee profile
    serializer = ProfileUpdateSerializer(
        current_employee,
        data=request.data,
        partial=True,
        context={"request": request},
    )

    if serializer.is_valid():
        serializer.save()

        return Response(
            {
                "message": "Profile updated successfully",
                "profile": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    return Response(
        {
            "message": "Profile update failed",
            "errors": serializer.errors,
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_mute_conversation(request, conversation_id):

    current_employee = get_current_employee(request)

    if not current_employee:
        return Response(
            {"message": "Employee profile not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    conversation = Conversation.objects.filter(
        id=conversation_id,
        is_deleted=False,
    ).first()

    if not conversation:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_active_participant = ConversationParticipant.objects.filter(
        conversation=conversation,
        employee=current_employee,
        is_deleted=False,
        left_at__isnull=True,
    ).exists()

    if not is_active_participant:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    if not conversation:
        return Response(
            {"message": "Conversation not found or access denied"},
            status=status.HTTP_404_NOT_FOUND,
        )

    is_muted = request.data.get("is_muted")

    if not isinstance(is_muted, bool):
        return Response(
            {"message": "is_muted must be true or false"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if is_muted:
        MutedConversation.objects.get_or_create(
            employee=current_employee,
            conversation=conversation,
        )
        message = "Conversation muted successfully"

    else:
        MutedConversation.objects.filter(
            employee=current_employee,
            conversation=conversation,
        ).delete()
        message = "Conversation unmuted successfully"

    return Response(
        {
            "message": message,
            "conversation_id": conversation.id,
            "is_muted": is_muted,
        },
        status=status.HTTP_200_OK,
    )
