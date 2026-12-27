"""The Hello60 agent: one brain on the server.

    perceive (nlu)  ->  decide (state + handlers)  ->  act (tools)  ->  check (policy)  ->  respond (render)

The phone sends what the person typed or tapped to POST /sessions/{id}/turn and draws what comes back. Every
turn is traced as one span, written to a redacted transcript, and counted in /metrics. See docs/AGENT_DESIGN.md.
"""
