"""Protect renovation session state while the local ADK runner saves a turn."""
import asyncio
from weakref import WeakValueDictionary

from google.adk.plugins.base_plugin import BasePlugin

BUSY_MESSAGE = "A request is already in progress for this session. Wait for it to finish, then retry."


class RenovationSessionTurns(BasePlugin):
    """Reject overlapping requests for the same session in this ADK process."""

    def __init__(self):
        super().__init__(name="renovation_session_turns")
        self._active = WeakValueDictionary()

    @staticmethod
    def _key(invocation):
        session = invocation.session
        return session.app_name, session.user_id, session.id

    def _release(self, key, turn_id):
        owner = self._active.get(key)
        if owner is not None and owner.invocation_id == turn_id:
            self._active.pop(key, None)

    async def on_user_message_callback(self, *, invocation_context, user_message):
        key = self._key(invocation_context)
        if self._active.get(key) is not None:
            # This hook runs before ADK appends the user message. A rejected
            # turn therefore cannot make the active turn's session stale.
            raise RuntimeError(BUSY_MESSAGE)
        self._active[key] = invocation_context
        turn_id = invocation_context.invocation_id
        task = asyncio.current_task()

        def release(_):
            self._release(key, turn_id)

        if task is not None:
            # Older runners can skip after_run when a stream is interrupted.
            task.add_done_callback(release)
        try:
            session = invocation_context.session
            config = getattr(invocation_context.run_config, "get_session_config", None)
            current = await invocation_context.session_service.get_session(
                app_name=session.app_name, user_id=session.user_id, session_id=session.id, config=config
            )
            if (
                current is None
                or current.last_update_time != session.last_update_time
                or [event.id for event in current.events] != [event.id for event in session.events]
            ):
                raise RuntimeError("The session changed while your request started. Please retry.")
        except BaseException:
            self._release(key, turn_id)
            if task is not None:
                task.remove_done_callback(release)
            raise

    async def after_run_callback(self, *, invocation_context):
        self._release(self._key(invocation_context), invocation_context.invocation_id)
