"""Publieke namen van LLM-plugin tools (methodenamen op DefaultPlugin / TeamAwarePlugin)."""

KNOWN_LLM_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "end_call",
        "handoff_to_agent",
        "new_claim",
        "new_or_updated_reminder",
        "notify_emergencies",
        "search_document",
        "send_sms",
        "speech_lang",
        "speech_speed",
        "talk_to_human",
        "updated_claim",
    }
)