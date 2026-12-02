"""The chat interface (M3, R10): how the platform hears people and answers them, which a chat
connector implements (in ``connectors``), and its fake (M37). The adapter posts everything a
run says, as the agent's own bot (AQ11): the model never chooses where to post, so the audience
check (M23) and the reactions (M35) happen whatever it does. A chat connector can also sign
people in to the web console (``SignIn``, R16), since a person is their chat login (D38)."""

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
from coworkers_platform.chat.signin import CALLBACK_PATH, FakeSignIn, SignIn, callback_url

__all__ = [
    "CALLBACK_PATH",
    "SOURCE_NOTE",
    "Action",
    "ChatInterface",
    "ChatUnavailable",
    "Click",
    "FakeChat",
    "FakeSignIn",
    "Handler",
    "Incoming",
    "PendingCall",
    "ReplyTo",
    "SignIn",
    "ThreadPost",
    "callback_url",
    "sign_action",
    "verify_action",
]
