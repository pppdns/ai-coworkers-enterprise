"""The chat interface runs reach people through (M3), its fake (M37), and the Mattermost
adapter (MS3). The adapter posts everything a run says, as the agent's own bot (AQ11): the
model never chooses where to post, so the audience check (M23) and the reactions (M35)
happen whatever it does."""

from coworkers_platform.chat.intake import Incoming, incoming, listen
from coworkers_platform.chat.interface import (
    ChatInterface,
    FakeChat,
    PendingCall,
    ReplyTo,
    ThreadPost,
)
from coworkers_platform.chat.mattermost import (
    ACTIONS_KEY_SECRET,
    EYES,
    Action,
    MattermostChat,
    bot_secret,
    load_mattermost,
    sign_action,
    verify_action,
    with_source_note,
)

__all__ = [
    "ACTIONS_KEY_SECRET",
    "EYES",
    "Action",
    "ChatInterface",
    "FakeChat",
    "Incoming",
    "MattermostChat",
    "PendingCall",
    "ReplyTo",
    "ThreadPost",
    "bot_secret",
    "incoming",
    "listen",
    "load_mattermost",
    "sign_action",
    "verify_action",
    "with_source_note",
]
