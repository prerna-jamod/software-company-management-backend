from django.utils import timezone
from django.db.models import Q
from django.core.exceptions import ValidationError
from django.db import transaction
import asyncio

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from chat.models import (
    Conversation,
    ConversationParticipant,
    BlockedUser,
    CallSession,
    CallParticipant,
)


# --------------------------------------------------
# DATABASE VALIDATION
# --------------------------------------------------
@database_sync_to_async
def create_call_session(caller, conversation_id, receiver_id, call_type):
    try:
        with transaction.atomic():
            # Lock both employees in a consistent order to prevent
            # simultaneous direct-call requests from bypassing Busy checks.
            employee_ids = sorted({caller.id, receiver_id})

            locked_employees = list(
                caller.__class__.objects.select_for_update()
                .filter(id__in=employee_ids)
                .order_by("id")
            )

            if len(locked_employees) != 2 or caller.id == receiver_id:
                return None

            conversation = Conversation.objects.filter(
                id=conversation_id,
                conversation_type="DIRECT",
                is_deleted=False,
            ).first()

            if not conversation:
                return None

            active_participants = set(
                ConversationParticipant.objects.filter(
                    conversation=conversation,
                    is_deleted=False,
                    left_at__isnull=True,
                ).values_list("employee_id", flat=True)
            )

            if active_participants != {caller.id, receiver_id}:
                return None

            blocked = BlockedUser.objects.filter(
                Q(blocker_id=caller.id, blocked_id=receiver_id)
                | Q(blocker_id=receiver_id, blocked_id=caller.id)
            ).exists()

            if blocked:
                return None

            active_statuses = ["RINGING", "ACCEPTED"]
            involved_employee_ids = [caller.id, receiver_id]

            # Check active direct calls for either employee.
            direct_call_exists = (
                CallSession.objects.filter(
                    conversation__conversation_type="DIRECT",
                    status__in=active_statuses,
                )
                .filter(
                    Q(caller_id__in=involved_employee_ids)
                    | Q(receiver_id__in=involved_employee_ids)
                )
                .exists()
            )

            # Also check whether either employee is already invited to
            # or participating in an active group call.
            group_call_exists = CallParticipant.objects.filter(
                employee_id__in=involved_employee_ids,
                status__in=["INVITED", "ACCEPTED"],
                call__conversation__conversation_type="GROUP",
                call__status__in=active_statuses,
            ).exists()

            is_busy = direct_call_exists or group_call_exists
            now = timezone.now()

            session = CallSession.objects.create(
                conversation=conversation,
                caller=caller,
                receiver_id=receiver_id,
                call_type=call_type,
                status="BUSY" if is_busy else "RINGING",
                ended_at=now if is_busy else None,
            )

            return {
                "call_id": str(session.id),
                "caller_id": caller.id,
                "receiver_id": receiver_id,
                "caller_name": caller.name,
                "conversation_id": conversation.id,
                "call_type": session.call_type,
                "status": session.status,
            }

    except (ValueError, TypeError, ValidationError):
        return None


@database_sync_to_async
def create_group_call_session(caller, conversation_id, call_type):
    try:
        with transaction.atomic():

            print("\n========== GROUP CALL DEBUG ==========")
            print("Conversation ID:", conversation_id)
            print("Caller Employee ID:", caller.id)
            print("Caller Name:", caller.name)

            conversation = Conversation.objects.filter(
                id=conversation_id,
                is_deleted=False,
            ).first()

            if not conversation:
                print("FAILED: Conversation does not exist or is deleted")
                return None

            print("Conversation Type:", conversation.conversation_type)
            print("Conversation Group Name:", conversation.group_name)

            if conversation.conversation_type != "GROUP":
                print("FAILED: Conversation type is not GROUP")
                return None

            participants = list(
                ConversationParticipant.objects.filter(
                    conversation=conversation,
                    is_deleted=False,
                    left_at__isnull=True,
                ).select_related("employee")
            )

            participant_ids = {p.employee_id for p in participants}

            print("Active Participant IDs:", participant_ids)
            print("Participant Count:", len(participant_ids))
            print("Caller ID:", caller.id)
            print("Caller Is Member:", caller.id in participant_ids)

            if caller.id not in participant_ids:
                print("FAILED: Caller is not an active group member")
                return None

            if len(participant_ids) < 2:
                print("FAILED: Less than 2 active participants")
                return None

            existing_call = CallSession.objects.filter(
                conversation=conversation,
                status__in=["RINGING", "ACCEPTED"],
            ).exists()

            print("Existing Active Call:", existing_call)

            if existing_call:
                print("FAILED: Another group call is already active")
                return None

            session = CallSession.objects.create(
                conversation=conversation,
                caller=caller,
                receiver=None,
                call_type=call_type,
                status="RINGING",
            )

            CallParticipant.objects.bulk_create(
                [
                    CallParticipant(
                        call=session,
                        employee_id=p.employee_id,
                        status="ACCEPTED" if p.employee_id == caller.id else "INVITED",
                        joined_at=(
                            timezone.now() if p.employee_id == caller.id else None
                        ),
                    )
                    for p in participants
                ]
            )

            invitees = [
                {
                    "employee_id": p.employee_id,
                    "employee_name": p.employee.name,
                }
                for p in participants
                if p.employee_id != caller.id
            ]

            print("SUCCESS: Group call created")
            print("Call ID:", session.id)
            print("======================================\n")

            return {
                "call_id": str(session.id),
                "caller_id": caller.id,
                "caller_name": caller.name,
                "conversation_id": conversation.id,
                "conversation_name": conversation.group_name,
                "call_type": session.call_type,
                "participants": invitees,
            }

    except Exception as e:
        print("GROUP CALL DATABASE ERROR:", repr(e))
        import traceback

        traceback.print_exc()
        return None


@database_sync_to_async
def get_group_call_participant(call_id, employee_id):

    return CallParticipant.objects.filter(
        call_id=call_id,
        employee_id=employee_id,
    ).exists()


@database_sync_to_async
def validate_group_call_signal(call_id, employee_id, peer_id):

    try:
        call = CallSession.objects.get(
            id=call_id,
            conversation__conversation_type="GROUP",
            status="ACCEPTED",
        )

        sender = CallParticipant.objects.filter(
            call=call,
            employee_id=employee_id,
            status="ACCEPTED",
        ).exists()

        receiver = CallParticipant.objects.filter(
            call=call,
            employee_id=peer_id,
            status="ACCEPTED",
        ).exists()

        return sender and receiver and employee_id != peer_id

    except (
        CallSession.DoesNotExist,
        ValueError,
        TypeError,
        ValidationError,
    ):
        return False


@database_sync_to_async
def update_group_call_participant(call_id, employee_id, action):
    try:
        with transaction.atomic():
            call = CallSession.objects.select_for_update().get(
                id=call_id,
                conversation__conversation_type="GROUP",
            )

            participant = (
                CallParticipant.objects.select_for_update()
                .select_related("employee")
                .filter(
                    call=call,
                    employee_id=employee_id,
                )
                .first()
            )

            if not participant:
                return None

            if call.status not in ["RINGING", "ACCEPTED"]:
                return None

            if participant.status != "INVITED":
                return None

            now = timezone.now()

            if action == "accept":
                participant.status = "ACCEPTED"
                participant.joined_at = now
                participant.save(update_fields=["status", "joined_at"])

                if call.status == "RINGING":
                    call.status = "ACCEPTED"
                    call.accepted_at = now
                    call.save(update_fields=["status", "accepted_at"])

            elif action == "reject":
                participant.status = "REJECTED"
                participant.left_at = now
                participant.save(update_fields=["status", "left_at"])

                pending_exists = CallParticipant.objects.filter(
                    call=call,
                    status="INVITED",
                ).exists()

                accepted_invitee_exists = (
                    CallParticipant.objects.filter(
                        call=call,
                        status="ACCEPTED",
                    )
                    .exclude(
                        employee_id=call.caller_id,
                    )
                    .exists()
                )

                # Rejecting the last invitee must NOT end the caller's call.
                # The caller can continue the call alone.
                if not pending_exists and not accepted_invitee_exists:
                    if call.status == "RINGING":
                        call.status = "ACCEPTED"
                        call.accepted_at = now
                        call.save(update_fields=["status", "accepted_at"])

            else:
                return None

            recipient_ids = list(
                CallParticipant.objects.filter(
                    call=call,
                )
                .exclude(
                    employee_id=employee_id,
                )
                .values_list(
                    "employee_id",
                    flat=True,
                )
            )

            return {
                "call_id": str(call.id),
                "employee_id": employee_id,
                "employee_name": participant.employee.name,
                "status": participant.status,
                "call_status": call.status,
                "recipient_ids": recipient_ids,
            }

    except (
        CallSession.DoesNotExist,
        ValueError,
        TypeError,
        ValidationError,
    ):
        return None


@database_sync_to_async
def update_call_session(call_id, employee_id, action):
    try:
        with transaction.atomic():
            call = CallSession.objects.select_for_update().filter(id=call_id).first()

            if not call:
                return None

            now = timezone.now()

            if action == "accept":
                if call.receiver_id != employee_id or call.status != "RINGING":
                    return None

                call.status = "ACCEPTED"
                call.accepted_at = now

            elif action == "reject":
                if call.receiver_id != employee_id or call.status != "RINGING":
                    return None

                call.status = "REJECTED"
                call.ended_at = now

            elif action == "cancel":
                if call.caller_id != employee_id or call.status != "RINGING":
                    return None

                call.status = "CANCELLED"
                call.ended_at = now

            elif action == "end":
                if call.status != "ACCEPTED":
                    return None

                if employee_id not in [
                    call.caller_id,
                    call.receiver_id,
                ]:
                    return None

                call.status = "ENDED"
                call.ended_at = now

                if call.accepted_at:
                    call.duration = int((now - call.accepted_at).total_seconds())

            else:
                return None

            call.save()

            peer_id = (
                call.receiver_id if employee_id == call.caller_id else call.caller_id
            )

            return {
                "call_id": str(call.id),
                "peer_id": peer_id,
                "status": call.status,
                "duration": call.duration,
            }

    except (
        ValidationError,
        ValueError,
        TypeError,
    ):
        return None


@database_sync_to_async
def mark_call_as_missed(call_id):
    try:
        with transaction.atomic():
            call = (
                CallSession.objects.select_for_update()
                .filter(
                    id=call_id,
                    conversation__conversation_type="DIRECT",
                )
                .first()
            )

            if not call or call.status != "RINGING":
                return None

            now = timezone.now()

            call.status = "MISSED"
            call.ended_at = now
            call.save(update_fields=["status", "ended_at"])

            return {
                "call_id": str(call.id),
                "caller_id": call.caller_id,
                "receiver_id": call.receiver_id,
                "status": call.status,
            }

    except (
        CallSession.DoesNotExist,
        ValidationError,
        ValueError,
        TypeError,
    ):
        return None


_call_timeout_tasks = set()


async def monitor_direct_call_timeout(channel_layer, call_id):
    try:
        await asyncio.sleep(30)

        missed_call = await mark_call_as_missed(call_id)

        if not missed_call:
            return

        for employee_id in [
            missed_call["caller_id"],
            missed_call["receiver_id"],
        ]:
            await channel_layer.group_send(
                f"employee_{employee_id}",
                {
                    "type": "call_missed",
                    "call_id": missed_call["call_id"],
                },
            )

    except asyncio.CancelledError:
        raise

    except Exception as error:
        print(f"Call timeout error: {error}")


def schedule_direct_call_timeout(channel_layer, call_id):
    task = asyncio.create_task(monitor_direct_call_timeout(channel_layer, call_id))

    _call_timeout_tasks.add(task)
    task.add_done_callback(_call_timeout_tasks.discard)


@database_sync_to_async
def validate_signal_sender(call_id, employee_id, peer_id):

    try:
        session = CallSession.objects.get(pk=call_id)

    except (CallSession.DoesNotExist, ValueError, TypeError, ValidationError):
        return False

    if session.status != "ACCEPTED":
        return False

    if employee_id not in [session.caller_id, session.receiver_id]:
        return False

    expected_peer = (
        session.receiver_id if employee_id == session.caller_id else session.caller_id
    )

    return expected_peer == peer_id


@database_sync_to_async
def leave_group_call_participant(call_id, employee_id):
    try:
        with transaction.atomic():

            call = (
                CallSession.objects.select_for_update()
                .filter(
                    id=call_id,
                    conversation__conversation_type="GROUP",
                    status__in=["RINGING", "ACCEPTED"],
                )
                .first()
            )

            if not call:
                return None

            participant = (
                CallParticipant.objects.select_for_update()
                .select_related("employee")
                .filter(
                    call=call,
                    employee_id=employee_id,
                    status="ACCEPTED",
                )
                .first()
            )

            if not participant:
                return None

            now = timezone.now()

            participant.status = "LEFT"
            participant.left_at = now
            participant.save(update_fields=["status", "left_at"])

            remaining_count = (
                CallParticipant.objects.filter(
                    call=call,
                    status="ACCEPTED",
                )
                .exclude(
                    employee_id=employee_id,
                )
                .count()
            )

            call_ended = remaining_count < 2

            if call_ended:
                call.status = "ENDED"
                call.ended_at = now

                if call.accepted_at:
                    call.duration = max(
                        0,
                        int((now - call.accepted_at).total_seconds()),
                    )

                call.save(
                    update_fields=[
                        "status",
                        "ended_at",
                        "duration",
                    ]
                )

                # Mark pending invitees as missed.
                CallParticipant.objects.filter(
                    call=call,
                    status="INVITED",
                ).update(
                    status="MISSED",
                    left_at=now,
                )

                # Mark all remaining accepted participants as left.
                CallParticipant.objects.filter(
                    call=call,
                    status="ACCEPTED",
                ).update(
                    status="LEFT",
                    left_at=now,
                )
            recipient_ids = list(
                CallParticipant.objects.filter(
                    call=call,
                )
                .exclude(
                    employee_id=employee_id,
                )
                .values_list(
                    "employee_id",
                    flat=True,
                )
            )

            return {
                "recipient_ids": recipient_ids,
                "employee_id": employee_id,
                "employee_name": participant.employee.name,
                "call_ended": call_ended,
            }

    except (
        CallSession.DoesNotExist,
        ValueError,
        TypeError,
        ValidationError,
    ):
        return None


@database_sync_to_async
def end_group_call_session(call_id, employee_id):
    try:
        with transaction.atomic():

            call = (
                CallSession.objects.select_for_update()
                .filter(
                    id=call_id,
                    conversation__conversation_type="GROUP",
                    caller_id=employee_id,
                    status__in=["RINGING", "ACCEPTED"],
                )
                .first()
            )

            if not call:
                return None

            now = timezone.now()

            participants = list(
                CallParticipant.objects.select_for_update().filter(
                    call=call,
                )
            )

            recipient_ids = [
                p.employee_id for p in participants if p.employee_id != employee_id
            ]

            CallParticipant.objects.filter(
                call=call,
                status="INVITED",
            ).update(
                status="MISSED",
                left_at=now,
            )

            CallParticipant.objects.filter(
                call=call,
                status="ACCEPTED",
            ).update(
                status="LEFT",
                left_at=now,
            )

            call.status = "CANCELLED" if call.status == "RINGING" else "ENDED"

            call.ended_at = now

            if call.accepted_at:
                call.duration = max(
                    0,
                    int((now - call.accepted_at).total_seconds()),
                )

            call.save(
                update_fields=[
                    "status",
                    "ended_at",
                    "duration",
                ]
            )

            return {
                "recipient_ids": recipient_ids,
            }

    except (
        CallSession.DoesNotExist,
        ValueError,
        TypeError,
        ValidationError,
    ):
        return None


# --------------------------------------------------
# CALL WEBSOCKET CONSUMER
# --------------------------------------------------


class CallConsumer(AsyncJsonWebsocketConsumer):

    async def connect(self):

        self.employee = self.scope.get("employee")

        if not self.employee:
            await self.close(code=4001)
            return

        self.employee_group = f"employee_{self.employee.id}"

        await self.channel_layer.group_add(
            self.employee_group,
            self.channel_name,
        )

        await self.accept()

    async def disconnect(self, close_code):

        if hasattr(self, "employee_group"):
            await self.channel_layer.group_discard(
                self.employee_group,
                self.channel_name,
            )

    async def receive_json(self, content, **kwargs):

        action = content.get("action")
        print("CALL WEBSOCKET RECEIVED:", content)

        if action == "call":
            await self.start_call(content)

        elif action == "accept":
            await self.accept_call(content)

        elif action == "reject":
            await self.reject_call(content)

        elif action == "cancel":
            await self.cancel_call(content)

        elif action == "end":
            await self.end_call(content)

        elif action in ["offer", "answer", "ice_candidate"]:
            await self.relay_webrtc_signal(content)

        elif action == "group_call":
            await self.start_group_call(content)

        elif action == "group_accept":
            await self.accept_group_call(content)

        elif action == "group_reject":
            await self.reject_group_call(content)

        elif action == "group_leave":
            await self.leave_group_call(content)

        elif action == "group_end":
            await self.end_group_call(content)

        else:
            print("INVALID CALL ACTION RECEIVED:", repr(action), content)
            await self.send_error(f"Invalid action: {action}")

    async def send_error(self, message):

        await self.send_json(
            {
                "action": "error",
                "message": message,
            }
        )

    # --------------------------------------------------
    # START CALL
    # --------------------------------------------------

    async def start_call(self, content):
        conversation_id = content.get("conversation_id")
        receiver_id = content.get("receiver_id")
        call_type = content.get("call_type", "audio")

        try:
            conversation_id = int(conversation_id)
            receiver_id = int(receiver_id)
        except (ValueError, TypeError):
            await self.send_error("Invalid conversation or receiver.")
            return

        if call_type not in ["audio", "video"]:
            await self.send_error("Invalid call type.")
            return

        session_data = await create_call_session(
            self.employee,
            conversation_id,
            receiver_id,
            call_type,
        )

        if not session_data:
            await self.send_error("Calling is not allowed for this conversation.")
            return

        if session_data["status"] == "BUSY":
            await self.send_json(
                {
                    "action": "call_busy",
                    "call_id": session_data["call_id"],
                    "receiver_id": receiver_id,
                    "message": "User is busy on another call.",
                }
            )
            return

        await self.channel_layer.group_send(
            f"employee_{receiver_id}",
            {
                "type": "call_invitation",
                **session_data,
            },
        )

        await self.send_json(
            {
                "action": "calling",
                "call_id": session_data["call_id"],
                "receiver_id": receiver_id,
                "call_type": call_type,
            }
        )

        schedule_direct_call_timeout(
            self.channel_layer,
            session_data["call_id"],
        )

    # --------------------------------------------------
    # GROUP CALL START
    # --------------------------------------------------

    async def start_group_call(self, content):

        conversation_id = content.get("conversation_id")
        call_type = content.get("call_type", "audio")

        try:
            conversation_id = int(conversation_id)
        except (ValueError, TypeError):
            await self.send_error("Invalid group conversation.")
            return

        if call_type not in ["audio", "video"]:
            await self.send_error("Invalid call type.")
            return

        session_data = await create_group_call_session(
            self.employee,
            conversation_id,
            call_type,
        )

        if not session_data:
            await self.send_error("Unable to start group call. Check group membership.")
            return

        group_participants = [
            {
                "employee_id": session_data["caller_id"],
                "employee_name": session_data["caller_name"],
                "status": "ACCEPTED",
            },
            *[
                {
                    "employee_id": participant["employee_id"],
                    "employee_name": participant["employee_name"],
                    "status": "INVITED",
                }
                for participant in session_data["participants"]
            ],
        ]

        for participant in session_data["participants"]:
            await self.channel_layer.group_send(
                f"employee_{participant['employee_id']}",
                {
                    "type": "group_call_invitation",
                    "call_id": session_data["call_id"],
                    "caller_id": session_data["caller_id"],
                    "caller_name": session_data["caller_name"],
                    "conversation_id": session_data["conversation_id"],
                    "conversation_name": session_data["conversation_name"],
                    "call_type": session_data["call_type"],
                    "participant_count": len(session_data["participants"]) + 1,
                    "participants": group_participants,
                },
            )

        await self.send_json(
            {
                "action": "group_call_started",
                "call_id": session_data["call_id"],
                "caller_id": session_data["caller_id"],
                "conversation_id": session_data["conversation_id"],
                "conversation_name": session_data["conversation_name"],
                "call_type": session_data["call_type"],
                "participants": session_data["participants"],
            }
        )

    async def group_call_invitation(self, event):

        await self.send_json(
            {
                "action": "incoming_group_call",
                "call_id": event["call_id"],
                "caller_id": event["caller_id"],
                "caller_name": event["caller_name"],
                "conversation_id": event["conversation_id"],
                "conversation_name": event["conversation_name"],
                "call_type": event["call_type"],
                "participant_count": event["participant_count"],
                "participants": event.get("participants", []),
            }
        )

    async def call_invitation(self, event):

        await self.send_json(
            {
                "action": "incoming_call",
                "call_id": event["call_id"],
                "caller_id": event["caller_id"],
                "caller_name": event["caller_name"],
                "conversation_id": event["conversation_id"],
                "call_type": event["call_type"],
            }
        )

    # --------------------------------------------------
    # ACCEPT CALL
    # --------------------------------------------------

    async def accept_call(self, content):

        call_id = content.get("call_id")

        if not call_id:
            await self.send_error("Call ID is required.")
            return

        result = await update_call_session(
            call_id,
            self.employee.id,
            "accept",
        )

        if not result:
            await self.send_error("Unable to accept this call.")
            return

        await self.channel_layer.group_send(
            f"employee_{result['peer_id']}",
            {
                "type": "call_accepted",
                "call_id": result["call_id"],
            },
        )

        await self.send_json(
            {
                "action": "call_accepted",
                "call_id": result["call_id"],
            }
        )

    async def call_accepted(self, event):

        await self.send_json(
            {
                "action": "call_accepted",
                "call_id": event["call_id"],
            }
        )

    # --------------------------------------------------
    # REJECT CALL
    # --------------------------------------------------

    async def reject_call(self, content):

        call_id = content.get("call_id")

        if not call_id:
            await self.send_error("Call ID is required.")
            return

        result = await update_call_session(
            call_id,
            self.employee.id,
            "reject",
        )

        if not result:
            await self.send_error("Unable to reject this call.")
            return

        await self.channel_layer.group_send(
            f"employee_{result['peer_id']}",
            {
                "type": "call_rejected",
                "call_id": result["call_id"],
            },
        )

        await self.send_json(
            {
                "action": "call_rejected",
                "call_id": result["call_id"],
            }
        )

    async def call_rejected(self, event):

        await self.send_json(
            {
                "action": "call_rejected",
                "call_id": event["call_id"],
            }
        )

    # --------------------------------------------------
    # CANCEL CALL
    # --------------------------------------------------

    async def cancel_call(self, content):

        call_id = content.get("call_id")

        if not call_id:
            await self.send_error("Call ID is required.")
            return

        result = await update_call_session(
            call_id,
            self.employee.id,
            "cancel",
        )

        if not result:
            await self.send_error("Unable to cancel this call.")
            return

        await self.channel_layer.group_send(
            f"employee_{result['peer_id']}",
            {
                "type": "call_cancelled",
                "call_id": result["call_id"],
            },
        )

        await self.send_json(
            {
                "action": "call_cancelled",
                "call_id": result["call_id"],
            }
        )

    async def call_cancelled(self, event):

        await self.send_json(
            {
                "action": "call_cancelled",
                "call_id": event["call_id"],
            }
        )

    async def call_missed(self, event):
        await self.send_json(
            {
                "action": "call_missed",
                "call_id": event["call_id"],
            }
        )

    # --------------------------------------------------
    # END CALL
    # --------------------------------------------------

    async def end_call(self, content):

        call_id = content.get("call_id")

        if not call_id:
            await self.send_error("Call ID is required.")
            return

        result = await update_call_session(
            call_id,
            self.employee.id,
            "end",
        )

        if not result:
            await self.send_error("Unable to end this call.")
            return

        await self.channel_layer.group_send(
            f"employee_{result['peer_id']}",
            {
                "type": "call_ended",
                "call_id": result["call_id"],
            },
        )

        await self.send_json(
            {
                "action": "call_ended",
                "call_id": result["call_id"],
            }
        )

    async def call_ended(self, event):

        await self.send_json(
            {
                "action": "call_ended",
                "call_id": event["call_id"],
            }
        )

    async def relay_webrtc_signal(self, content):

        call_id = content.get("call_id")
        peer_id = content.get("peer_id")
        signal_data = content.get("data")
        action = content.get("action")

        try:
            peer_id = int(peer_id)
        except (ValueError, TypeError):
            await self.send_error("Invalid peer.")
            return

        if (
            not call_id
            or action not in ["offer", "answer", "ice_candidate"]
            or not isinstance(signal_data, dict)
        ):
            await self.send_error("Invalid signaling data.")
            return

        is_group_call = await self.is_group_call(call_id)

        if is_group_call:
            is_valid = await validate_group_call_signal(
                call_id,
                self.employee.id,
                peer_id,
            )
        else:
            is_valid = await validate_signal_sender(
                call_id,
                self.employee.id,
                peer_id,
            )

        if not is_valid:
            await self.send_error("Unauthorized call signaling.")
            return

        await self.channel_layer.group_send(
            f"employee_{peer_id}",
            {
                "type": "webrtc_signal",
                "action": action,
                "call_id": call_id,
                "sender_id": self.employee.id,
                "data": signal_data,
            },
        )

        # --------------------------------------------------

    # CHECK GROUP CALL
    # --------------------------------------------------

    async def is_group_call(self, call_id):

        try:
            return await database_sync_to_async(
                lambda: CallSession.objects.filter(
                    id=call_id,
                    conversation__conversation_type="GROUP",
                ).exists()
            )()

        except (ValueError, TypeError, ValidationError):
            return False

    # --------------------------------------------------

    # GROUP CALL ACCEPT
    # --------------------------------------------------

    async def accept_group_call(self, content):

        call_id = content.get("call_id")

        if not call_id:
            await self.send_error("Call ID is required.")
            return

        result = await update_group_call_participant(
            call_id,
            self.employee.id,
            "accept",
        )

        if not result:
            await self.send_error("Unable to accept group call.")
            return

        for employee_id in result["recipient_ids"]:
            await self.channel_layer.group_send(
                f"employee_{employee_id}",
                {
                    "type": "group_participant_update",
                    "call_id": result["call_id"],
                    "employee_id": result["employee_id"],
                    "employee_name": result["employee_name"],
                    "status": result["status"],
                    "call_status": result["call_status"],
                },
            )

        await self.send_json(
            {
                "action": "group_call_accepted",
                "call_id": result["call_id"],
                "employee_id": result["employee_id"],
            }
        )

    # --------------------------------------------------
    # GROUP CALL REJECT
    # --------------------------------------------------

    async def reject_group_call(self, content):

        call_id = content.get("call_id")

        if not call_id:
            await self.send_error("Call ID is required.")
            return

        result = await update_group_call_participant(
            call_id,
            self.employee.id,
            "reject",
        )

        if not result:
            await self.send_error("Unable to reject group call.")
            return

        for employee_id in result["recipient_ids"]:
            await self.channel_layer.group_send(
                f"employee_{employee_id}",
                {
                    "type": "group_participant_update",
                    "call_id": result["call_id"],
                    "employee_id": result["employee_id"],
                    "employee_name": result["employee_name"],
                    "status": result["status"],
                    "call_status": result["call_status"],
                },
            )

        if result["call_status"] == "ENDED":
            for employee_id in result["recipient_ids"]:
                await self.channel_layer.group_send(
                    f"employee_{employee_id}",
                    {
                        "type": "group_call_ended",
                        "call_id": result["call_id"],
                    },
                )

        await self.send_json(
            {
                "action": "group_call_rejected",
                "call_id": result["call_id"],
            }
        )

    # --------------------------------------------------
    # GROUP PARTICIPANT UPDATE EVENT
    # --------------------------------------------------

    async def group_participant_update(self, event):

        await self.send_json(
            {
                "action": "group_participant_update",
                "call_id": event["call_id"],
                "employee_id": event["employee_id"],
                "employee_name": event["employee_name"],
                "status": event["status"],
                "call_status": event["call_status"],
            }
        )

    # --------------------------------------------------
    # GROUP CALL LEAVE
    # --------------------------------------------------

    async def leave_group_call(self, content):

        call_id = content.get("call_id")

        if not call_id:
            await self.send_error("Call ID is required.")
            return

        result = await leave_group_call_participant(
            call_id,
            self.employee.id,
        )

        if not result:
            await self.send_error("Unable to leave group call.")
            return

        for employee_id in result["recipient_ids"]:
            await self.channel_layer.group_send(
                f"employee_{employee_id}",
                {
                    "type": "group_participant_update",
                    "call_id": call_id,
                    "employee_id": result["employee_id"],
                    "employee_name": result["employee_name"],
                    "status": "LEFT",
                    "call_status": ("ENDED" if result["call_ended"] else "ACCEPTED"),
                },
            )

        if result["call_ended"]:
            for employee_id in result["recipient_ids"]:
                await self.channel_layer.group_send(
                    f"employee_{employee_id}",
                    {
                        "type": "group_call_ended",
                        "call_id": call_id,
                    },
                )

        await self.send_json(
            {
                "action": "group_call_left",
                "call_id": call_id,
                "call_ended": result["call_ended"],
            }
        )

    # --------------------------------------------------
    # GROUP CALL END EVENT
    # --------------------------------------------------

    async def group_call_ended(self, event):

        await self.send_json(
            {
                "action": "group_call_ended",
                "call_id": event["call_id"],
            }
        )

    # --------------------------------------------------
    # GROUP CALL END BY CALLER
    # --------------------------------------------------

    async def end_group_call(self, content):

        call_id = content.get("call_id")

        if not call_id:
            await self.send_error("Call ID is required.")
            return

        result = await end_group_call_session(
            call_id,
            self.employee.id,
        )

        if not result:
            await self.send_error(
                "Unable to end group call. Only the caller can end it."
            )
            return

        for employee_id in result["recipient_ids"]:
            await self.channel_layer.group_send(
                f"employee_{employee_id}",
                {
                    "type": "group_call_ended",
                    "call_id": call_id,
                },
            )

        await self.send_json(
            {
                "action": "group_call_ended",
                "call_id": call_id,
            }
        )

    # --------------------------------------------------
    # WEBRTC SIGNAL EVENT
    # --------------------------------------------------

    async def webrtc_signal(self, event):

        await self.send_json(
            {
                "action": event["action"],
                "call_id": event["call_id"],
                "sender_id": event["sender_id"],
                "data": event["data"],
            }
        )
