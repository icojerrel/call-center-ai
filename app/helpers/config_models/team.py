from enum import Enum

from pydantic import BaseModel, Field, model_validator


class AgentRoleEnum(str, Enum):
    """Rol van een AI-agent binnen het callcenter-team."""

    TRIAGE = "triage"
    SPECIALIST = "specialist"
    COMPLIANCE = "compliance"
    SUPERVISOR = "supervisor"
    HUMAN_ESCALATION = "human_escalation"


class TeamAgentModel(BaseModel):
    """Eén virtuele medewerker in het team."""

    id: str = Field(
        description="Stabiele sleutel voor routing en handoffs, bijv. 'intake-nl'.",
        min_length=1,
    )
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
        for agent in self.agents:
            unknown = set(agent.handoff_to) - agent_set
            if unknown:
                msg = (
                    f"agent '{agent.id}' verwijst naar onbekende handoff_to: "
                    f"{sorted(unknown)}"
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