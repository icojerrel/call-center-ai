from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AgentRoleEnum(str, Enum):
    """Rol van een AI-agent binnen het callcenter-team."""

    TRIAGE = "triage"
    SPECIALIST = "specialist"
    COMPLIANCE = "compliance"
    SUPERVISOR = "supervisor"
    HUMAN_ESCALATION = "human_escalation"


class TeamAgentModel(BaseModel):
    """Eén virtuele medewerker in het team."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        description="Stabiele sleutel voor routing en handoffs, bijv. 'intake-nl'.",
        min_length=1,
    )

    @field_validator("id")
    @classmethod
    def _strip_id(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            msg = "agent id mag niet leeg zijn"
            raise ValueError(msg)
        return stripped
    name: str
    role: AgentRoleEnum
    description: str
    system_prompt_addon: str | None = Field(
        default=None,
        description="Optionele aanvulling op het systeemprompt voor deze agent.",
    )
    handoff_to: list[str] = Field(
        default_factory=list,
        description="Agent-IDs waarnaar deze agent mag doorverbinden.",
    )
    entry_point: bool = Field(
        default=False,
        description="Eerste agent bij start van het gesprek (exact één verplicht als team actief).",
    )


class TeamModel(BaseModel):
    """Configuratie van een multi-agent callcenter-team."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    name: str = "default"
    agents: list[TeamAgentModel] = Field(default_factory=list)
    audit_handoffs: bool = Field(
        default=True,
        description="Schrijf handoff-gebeurtenissen naar de enterprise-auditstub.",
    )

    @model_validator(mode="after")
    def _validate_team(self) -> "TeamModel":
        if not self.enabled:
            return self
        if not self.agents:
            msg = "team.enabled is true maar er zijn geen agents geconfigureerd"
            raise ValueError(msg)
        ids = [agent.id for agent in self.agents]
        if len(ids) != len(set(ids)):
            msg = "team.agents bevat dubbele id-waarden"
            raise ValueError(msg)
        entry_points = [agent for agent in self.agents if agent.entry_point]
        if len(entry_points) != 1:
            msg = "team.enabled vereist precies één agent met entry_point: true"
            raise ValueError(msg)
        agent_set = set(ids)
        entry_id = entry_points[0].id
        for agent in self.agents:
            if agent.id in agent.handoff_to:
                msg = f"agent '{agent.id}' mag niet naar zichzelf handoffen"
                raise ValueError(msg)
            unknown = set(agent.handoff_to) - agent_set
            if unknown:
                msg = (
                    f"agent '{agent.id}' verwijst naar onbekende handoff_to: "
                    f"{sorted(unknown)}"
                )
                raise ValueError(msg)

        reachable = _reachable_agent_ids(self.agents, entry_id)
        unreachable = agent_set - reachable
        if unreachable:
            msg = (
                "agents niet bereikbaar vanaf entry_point via handoff_to: "
                f"{sorted(unreachable)}"
            )
            raise ValueError(msg)
        return self

    def agent_by_id(self, agent_id: str) -> TeamAgentModel | None:
        return next((agent for agent in self.agents if agent.id == agent_id), None)

    def entry_agent(self) -> TeamAgentModel:
        for agent in self.agents:
            if agent.entry_point:
                return agent
        raise ValueError("Geen entry_point-agent geconfigureerd")


def _reachable_agent_ids(
    agents: list[TeamAgentModel],
    entry_id: str,
) -> set[str]:
    by_id = {agent.id: agent for agent in agents}
    seen: set[str] = set()
    queue = [entry_id]
    while queue:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        agent = by_id.get(current)
        if not agent:
            continue
        queue.extend(agent.handoff_to)
    return seen