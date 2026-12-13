from app.helpers.config_models.team import AgentRoleEnum, TeamAgentModel, TeamModel
from app.helpers.team_routing import resolve_active_agent_id
from app.models.call import CallStateModel

_ROLE_TOOL_BLACKLIST: dict[AgentRoleEnum, frozenset[str]] = {
    AgentRoleEnum.COMPLIANCE: frozenset({"send_sms"}),
}


def role_default_tool_blacklist(role: AgentRoleEnum) -> set[str]:
    return set(_ROLE_TOOL_BLACKLIST.get(role, frozenset()))


def effective_tool_blacklist_for_agent(agent: TeamAgentModel) -> set[str]:
    blocked = role_default_tool_blacklist(agent.role) | set(agent.tool_blacklist)
    if (
        agent.role == AgentRoleEnum.COMPLIANCE
        and agent.policy.allow_send_sms
        and "send_sms" not in agent.tool_blacklist
    ):
        blocked.discard("send_sms")
    return blocked


def merge_team_tool_blacklist(
    team: TeamModel,
    call: CallStateModel,
    base: set[str],
) -> set[str]:
    if not team.enabled:
        return set(base)
    agent_id = resolve_active_agent_id(team, call.active_agent_id)
    agent = team.agent_by_id(agent_id)
    if not agent:
        return set(base)
    return set(base) | effective_tool_blacklist_for_agent(agent)