from app.helpers.config_models.team import TeamModel
from app.helpers.team_routing import agent_display, resolve_active_agent_id


def team_chat_context(
    team: TeamModel,
    active_agent_id: str | None,
) -> tuple[str, str]:
    """
    Bouw team-secties voor chat_system.

    Returns:
        (team_agent_focus, team_agent_chat_fragment)
    """
    if not team.enabled:
        return "Not applicable.", ""

    agent_id = resolve_active_agent_id(team, active_agent_id)
    agent = team.agent_by_id(agent_id)
    label = agent_display(team, agent_id)
    focus_parts = [f"Actieve agent: {label}."]
    if agent and agent.prompt_addon:
        focus_parts.append(agent.prompt_addon)
    team_agent_focus = " ".join(focus_parts)

    fragment = ""
    if agent and agent.chat_system_fragment:
        fragment = f"\n{agent.chat_system_fragment.strip()}\n"
    return team_agent_focus, fragment