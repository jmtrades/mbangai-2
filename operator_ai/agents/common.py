def next_slots(n=3, hours=None):
    """Labels of the next free slots, read from the workspace's calendar through calendar_port (Google, GoHighLevel or the Demo calendar)."""
    from .. import calendar_port
    return [s.label for s in calendar_port.free_slots(n=n)]
