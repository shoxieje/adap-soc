"""Gemini declarations for the pending M1 and M3 tool contracts."""

M1_M3_TOOLS = (
    {"name": "receive_m1_result", "description": "Request the sanitized M1 check result."},
    {"name": "output_m1_result", "description": "Propose returning an explanation to M1."},
    {"name": "receive_m3_result", "description": "Request the sanitized M3 risk result."},
    {"name": "output_m3_result", "description": "Propose returning an explanation to M3."},
)

# Add parameter schemas and inject handlers after the data contracts are agreed.


def receive_m1_result() -> None:
    """Placeholder for receiving results from M1."""
    pass


def output_m1_result() -> None:
    """Placeholder for sending results to M1."""
    pass


def receive_m3_result() -> None:
    """Placeholder for receiving results from M3."""
    pass


def output_m3_result() -> None:
    """Placeholder for sending results to M3."""
    pass
