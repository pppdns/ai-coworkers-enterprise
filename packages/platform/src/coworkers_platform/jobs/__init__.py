"""The job queue (M18, S2): oldest job first, claimed with a lease that the worker renews.

An expired lease is how a crashed worker is noticed (M14): the job is claimed again and its
``attempts`` goes up. Deciding when attempts are used up belongs to the caller (``runs``).
Every function takes a connection, so the caller chooses the transaction.
"""

from coworkers_platform.jobs.queue import (
    CHANNEL,
    Job,
    claim,
    enqueue,
    fail,
    finish,
    renew,
    retry_later,
)

__all__ = ["CHANNEL", "Job", "claim", "enqueue", "fail", "finish", "renew", "retry_later"]
