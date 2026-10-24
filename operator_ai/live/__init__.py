"""Live integrations (Meta, Google Calendar) and the network layer they share.

Every module here is the code that will run live. Each one is gated per tenant by an owner setting that defaults OFF
(live_meta_enabled, live_calendar_enabled) plus credentials in that tenant's encrypted vault. Nothing in this package
sends a message by itself: every write that reaches a real person or spends money goes through the approval queue."""
