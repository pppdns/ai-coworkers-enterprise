"""The chat interface (M3, R10): how the platform hears people and answers them, which a chat
connector implements (in ``connectors``), and its fake (M37). The adapter posts everything a
run says, as the agent's own bot (AQ11): the model never chooses where to post, so the audience
check (M23) and the reactions (M35) happen whatever it does."""

from coworkers_platform.chat.actions import Action, sign_action, verify_action
from coworkers_platform.chat.interface import (
    SOURCE_NOTE,
    ChatInterface,
    ChatUnavailable,
    Click,
    FakeChat,
    Handler,
    Incoming,
    PendingCall,
    ReplyTo,
    ThreadPost,
)

__all__ = [
    "SOURCE_NOTE",
    "Action",
    "ChatInterface",
    "ChatUnavailable",
    "Click",
    "FakeChat",
    "Handler",
    "Incoming",
    "PendingCall",
    "ReplyTo",
    "ThreadPost",
    "sign_action",
    "verify_action",
]
