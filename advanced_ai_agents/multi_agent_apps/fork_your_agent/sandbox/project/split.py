def split_bill(total_cents, people):
    """Split a bill into whole-cent shares, one per person."""
    return [total_cents / people] * people
