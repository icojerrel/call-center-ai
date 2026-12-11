from app.helpers.config_models.team import TeamModel
from app.models.team import HandoffRecordModel


class HandoffError(ValueError):
    """Handoff kon niet worden uitgevoerd."""


def resolve_active_agent_id(team: TeamModel, current: str | None) -> str:
    """Bepaal welke agent nu het gesprek voert."""
    if current and team.agent_by_id(current):
        return current
    return team.entry_agent().id


def can_handoff(team: TeamModel, from_agent_id: str, to_agent_id: str) -> bool:
    from_agent = team.agent_by_id(from_agent_id)
    if not from_agent:
        return False
    return (
        to_agent_id in from_agent.handoff_to
        and team.agent_by_id(to_agent_id) is not None
    )


def perform_handoff(
    team: TeamModel,
    *,
    from_agent_id: str | None,
    to_agent_id: str,
    reason: str,
    summary: str,
) -> tuple[str, HandoffRecordModel]:
    """
    Valideer en bouw een handoff-record. Retourneert nieuwe active_agent_id en record.
    """
    if not team.enabled:
        raise HandoffError("Teamfunctie is niet ingeschakeld")

    if from_agent_id and not team.agent_by_id(from_agent_id):
        raise HandoffError(f"Onbekende bronagent '{from_agent_id}'")

    resolved_from = resolve_active_agent_id(team, from_agent_id)
    to_agent = team.agent_by_id(to_agent_id)
    if not to_agent:
        raise HandoffError(f"Onbekende doelagent '{to_agent_id}'")

    if not can_handoff(team, resolved_from, to_agent_id):
        from_agent = team.agent_by_id(resolved_from)
        allowed = from_agent.handoff_to if from_agent else []
        raise HandoffError(
            f"Handoff van '{resolved_from}' naar '{to_agent_id}' is niet toegestaan. "
            f"Toegestaan: {allowed}"
        )

    record = HandoffRecordModel(
        from_agent_id=resolved_from,
        to_agent_id=to_agent_id,
        reason=reason,
        summary=summary,
    )
    return to_agent_id, record


def agent_display(team: TeamModel, agent_id: str) -> str:
    agent = team.agent_by_id(agent_id)
    if not agent:
        return agent_id
    return f"{agent.name} ({agent.role.value})"


def active_agent_prompt_addon(team: TeamModel, agent_id: str) -> str:
    agent = team.agent_by_id(agent_id)
    if not agent or not agent.system_prompt_addon:
        return ""
    return agent.system_prompt_addon


def team_roster_for_llm(team: TeamModel, current_agent_id: str) -> str:
    """Tekstueel overzicht voor LLM-tooldocumentatie."""
    lines = ["# Teamrooster", f"Huidige agent: {agent_display(team, current_agent_id)}"]
    for agent in team.agents:
        targets = ", ".join(agent.handoff_to) if agent.handoff_to else "geen"
        lines.append(
            f"- id={agent.id}, rol={agent.role.value}, handoff_to=[{targets}]: "
            f"{agent.description}"
        )
    return "\n".join(lines)