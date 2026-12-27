def describe_error(error: BaseException) -> str:
    """Return the underlying messages, looking inside TaskGroup exception groups."""
    if isinstance(error, BaseExceptionGroup):
        return "; ".join(dict.fromkeys(map(describe_error, error.exceptions)))
    return str(error) or type(error).__name__


class SupersededAttempt(Exception):
    """A newer generation attempt owns this trip; this one must not write to it."""
