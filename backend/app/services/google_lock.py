"""Single-process Google operation synchronization."""

from threading import RLock
from functools import wraps


google_operation_lock = RLock()


def serialized_google_operation(function):

    @wraps(function)
    def wrapped(*args, **kwargs):

        with google_operation_lock:
            return function(*args, **kwargs)

    return wrapped
