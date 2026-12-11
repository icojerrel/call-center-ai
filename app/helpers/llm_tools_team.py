import asyncio
from typing import Annotated

from azure.ai.inference.models import ChatCompletionsToolDefinition

from app.helpers.cache import lru_acache
from app.helpers.config import CONFIG
from app.helpers.llm_tools import DefaultPlugin
from app.helpers.llm_utils import _function_schema
from app.helpers.team_audit import record_team_handoff
from app.helpers.team_routing import (
    HandoffError,
    perform_handoff,
    resolve_active_agent_id,
    team_roster_for_llm,
)


class TeamAwarePlugin(DefaultPlugin):
    """
    Uitbreiding op DefaultPlugin met multi-agent routing en handoffs.
    Claim-data blijft op CallStateModel; active_agent_id en handoff_history delen teamstatus.
    """

    @lru_acache()
    async def to_openai(
        self,
        blacklist: frozenset[str],
    ) -> list[ChatCompletionsToolDefinition]:
        functions = self._available_functions(frozenset(blacklist))
        team = CONFIG.team
        render_kwargs: dict = {"call": self.call}
        if team.enabled:
            render_kwargs["config_team"] = team
            render_kwargs["team_roster"] = team_roster_for_llm(
                team,
                resolve_active_agent_id(team, self.call.active_agent_id),
            )
        return await asyncio.gather(
            *[
                _function_schema(func, **render_kwargs)
                for func in functions
            ]
        )

    async def handoff_to_agent(
        self,
        target_agent_id: Annotated[
            str,
            """
            ID van de doelagent. Alleen IDs uit handoff_to van de huidige agent.

            # Team
            {% if config_team and config_team.enabled %}
            {{ team_roster }}
            {% else %}
            Team niet geconfigureerd.
            {% endif %}
            """,
        ],
        reason: Annotated[
            str,
            "Korte reden voor de overdracht, in het Engels voor de audittrail.",
        ],
        summary: Annotated[
            str,
            "Samenvatting voor de volgende agent: feiten, claimstatus, open punten.",
        ],
        customer_response: Annotated[
            str,
            """
            Phrase used to confirm the handoff, in the same language as the customer.

            # Rules
            - Present tense, one short sentence
            - Only phrase a successful transfer to the target agent

            # Examples
            - Ik schakel je door naar onze specialist.
            - Een moment, ik geef je door aan mijn collega.
            """,
        ],
    ) -> str:
        """
        Gebruik wanneer een andere AI-agent in het team het gesprek beter kan voortzetten.

        # Gedrag
        1. Valideert of de handoff is toegestaan
        2. Werkt gedeelde teamstatus bij (active_agent_id, handoff_history)
        3. Schrijft een auditrecord (enterprise-stub)

        # Regels
        - Vraag expliciete toestemming als de klant niet om een specialist vraagt
        - Geef een volledige summary zodat de klant niet opnieuw alles hoeft uit te leggen
        - Gebruik niet direct na een mislukte recall

        # Voorbeelden
        - Klant heeft een complex compliance-vraagstuk
        - Intake is afgerond en specialist moet de claim afronden
        """
        team = CONFIG.team
        if not team.enabled:
            return "Team handoffs are disabled in configuration"

        source_agent_id = resolve_active_agent_id(team, self.call.active_agent_id)

        try:
            new_agent_id, record = perform_handoff(
                team,
                from_agent_id=source_agent_id,
                to_agent_id=target_agent_id,
                reason=reason,
                summary=summary,
            )
        except HandoffError as error:
            return str(error)

        self.call.active_agent_id = new_agent_id
        self.call.handoff_history.append(record)

        if team.audit_handoffs:
            await record_team_handoff(
                self.call,
                record,
                team_name=team.name,
            )

        await self.tts_callback(customer_response)

        next_agent = team.agent_by_id(new_agent_id)
        addon = (
            next_agent.system_prompt_addon
            if next_agent and next_agent.system_prompt_addon
            else ""
        )
        roster = team_roster_for_llm(team, new_agent_id)
        res = f"Handoff completed to agent '{new_agent_id}'."
        if addon:
            res += f"\n# Agent focus\n{addon}"
        res += f"\n{roster}"
        return res