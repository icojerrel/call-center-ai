import pytest
from pydantic import ValidationError

from app.helpers.config_models.team import (
    AgentRoleEnum,
    TeamAgentModel,
    TeamAgentPolicyModel,
    TeamModel,
)
from app.helpers.team_prompt import team_chat_context
from app.helpers.team_tools import (
    effective_tool_blacklist_for_agent,
    merge_team_tool_blacklist,
)
from app.helpers.team_routing import HandoffError, can_handoff, perform_handoff, resolve_active_agent_id
from app.models.call import CallInitiateModel, CallStateModel
from app.models.team import HandoffRecordModel


def _sample_team() -> TeamModel:
    return TeamModel(
        enabled=True,
        name="test-team",
        agents=[
            TeamAgentModel(
                id="intake",
                name="Intake",
                role=AgentRoleEnum.TRIAGE,
                description="Eerste lijn",
                entry_point=True,
                handoff_to=["specialist"],
            ),
            TeamAgentModel(
                id="specialist",
                name="Specialist",
                role=AgentRoleEnum.SPECIALIST,
                description="Claimexpert",
                handoff_to=[],
            ),
        ],
    )


def test_team_model_requires_single_entry_point() -> None:
    with pytest.raises(ValidationError):
        TeamModel(
            enabled=True,
            agents=[
                TeamAgentModel(
                    id="a",
                    name="A",
                    role=AgentRoleEnum.TRIAGE,
                    description="x",
                    entry_point=True,
                    handoff_to=[],
                ),
                TeamAgentModel(
                    id="b",
                    name="B",
                    role=AgentRoleEnum.TRIAGE,
                    description="y",
                    entry_point=True,
                    handoff_to=[],
                ),
            ],
        )


def test_team_model_rejects_unknown_handoff_target() -> None:
    with pytest.raises(ValidationError):
        TeamModel(
            enabled=True,
            agents=[
                TeamAgentModel(
                    id="intake",
                    name="Intake",
                    role=AgentRoleEnum.TRIAGE,
                    description="x",
                    entry_point=True,
                    handoff_to=["missing"],
                ),
            ],
        )


def test_resolve_active_agent_defaults_to_entry() -> None:
    team = _sample_team()
    assert resolve_active_agent_id(team, None) == "intake"
    assert resolve_active_agent_id(team, "specialist") == "specialist"


def test_perform_handoff_success() -> None:
    team = _sample_team()
    new_id, record = perform_handoff(
        team,
        from_agent_id="intake",
        to_agent_id="specialist",
        reason="Complex claim",
        summary="Policy DEC123, rear-end collision, no injuries",
    )
    assert new_id == "specialist"
    assert record.to_agent_id == "specialist"
    assert record.from_agent_id == "intake"


def test_perform_handoff_rejects_invalid_edge() -> None:
    team = _sample_team()
    with pytest.raises(HandoffError):
        perform_handoff(
            team,
            from_agent_id="specialist",
            to_agent_id="intake",
            reason="Back",
            summary="N/A",
        )


def test_perform_handoff_rejects_unknown_source_agent() -> None:
    team = _sample_team()
    with pytest.raises(HandoffError):
        perform_handoff(
            team,
            from_agent_id="ghost",
            to_agent_id="specialist",
            reason="X",
            summary="Y",
        )


def test_team_model_rejects_self_handoff() -> None:
    with pytest.raises(ValidationError):
        TeamModel(
            enabled=True,
            agents=[
                TeamAgentModel(
                    id="intake",
                    name="Intake",
                    role=AgentRoleEnum.TRIAGE,
                    description="x",
                    entry_point=True,
                    handoff_to=["intake"],
                ),
            ],
        )


def test_team_model_rejects_unreachable_agent() -> None:
    with pytest.raises(ValidationError):
        TeamModel(
            enabled=True,
            agents=[
                TeamAgentModel(
                    id="intake",
                    name="Intake",
                    role=AgentRoleEnum.TRIAGE,
                    description="x",
                    entry_point=True,
                    handoff_to=[],
                ),
                TeamAgentModel(
                    id="orphan",
                    name="Orphan",
                    role=AgentRoleEnum.SPECIALIST,
                    description="y",
                    handoff_to=[],
                ),
            ],
        )


def test_can_handoff_matrix() -> None:
    team = _sample_team()
    assert can_handoff(team, "intake", "specialist")
    assert not can_handoff(team, "specialist", "intake")


@pytest.mark.asyncio
async def test_handoff_tool_updates_call_state(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.helpers.llm_tools_team import TeamAwarePlugin

    team = _sample_team()
    fake_config = SimpleNamespace(team=team)
    monkeypatch.setattr("app.helpers.llm_tools_team.CONFIG", fake_config)

    call = CallStateModel(
        initiate=CallInitiateModel(
            agent_phone_number="+33612345678",  # pyright: ignore
            bot_company="Contoso",
            bot_name="Bot",
            phone_number="+33699999999",  # pyright: ignore
        ),
        voice_id="test",
        active_agent_id="intake",
    )

    async def _post(_call: CallStateModel) -> None:
        pass

    async def _tts(_text: str) -> None:
        pass

    plugin = TeamAwarePlugin(
        call=call,
        client=object(),  # type: ignore[arg-type]
        post_callback=_post,
        scheduler=object(),  # type: ignore[arg-type]
        tts_callback=_tts,
        tts_client=object(),  # type: ignore[arg-type]
    )

    result = await plugin.handoff_to_agent(
        target_agent_id="specialist",
        reason="Needs expertise",
        summary="Customer verified, incident logged",
        customer_response="Ik schakel door naar een specialist.",
    )

    assert "specialist" in result
    assert call.active_agent_id == "specialist"
    assert len(call.handoff_history) == 1
    assert isinstance(call.handoff_history[0], HandoffRecordModel)


@pytest.mark.asyncio
async def test_handoff_tool_rejects_invalid_target(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.helpers.llm_tools_team import TeamAwarePlugin

    team = _sample_team()
    monkeypatch.setattr(
        "app.helpers.llm_tools_team.CONFIG",
        SimpleNamespace(team=team),
    )

    call = CallStateModel(
        initiate=CallInitiateModel(
            agent_phone_number="+33612345678",  # pyright: ignore
            bot_company="Contoso",
            bot_name="Bot",
            phone_number="+33699999999",  # pyright: ignore
        ),
        voice_id="test",
        active_agent_id="intake",
    )

    async def _post(_call: CallStateModel) -> None:
        pass

    tts_calls: list[str] = []

    async def _tts(text: str) -> None:
        tts_calls.append(text)

    plugin = TeamAwarePlugin(
        call=call,
        client=object(),  # type: ignore[arg-type]
        post_callback=_post,
        scheduler=object(),  # type: ignore[arg-type]
        tts_callback=_tts,
        tts_client=object(),  # type: ignore[arg-type]
    )

    result = await plugin.handoff_to_agent(
        target_agent_id="ghost",
        reason="Loop",
        summary="N/A",
        customer_response="Doorverbinden.",
    )

    assert "onbekende" in result.lower() or "niet toegestaan" in result.lower()
    assert call.active_agent_id == "intake"
    assert call.handoff_history == []
    assert tts_calls == []


@pytest.mark.asyncio
async def test_handoff_tool_skips_audit_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from app.helpers import team_audit
    from app.helpers.llm_tools_team import TeamAwarePlugin

    team = _sample_team()
    team = team.model_copy(update={"audit_handoffs": False})
    monkeypatch.setattr(
        "app.helpers.llm_tools_team.CONFIG",
        SimpleNamespace(team=team),
    )

    audit_calls: list[str] = []

    async def _audit(*args, **kwargs) -> None:  # noqa: ANN002, ANN003
        audit_calls.append("called")

    monkeypatch.setattr(team_audit, "record_team_handoff", _audit)

    call = CallStateModel(
        initiate=CallInitiateModel(
            agent_phone_number="+33612345678",  # pyright: ignore
            bot_company="Contoso",
            bot_name="Bot",
            phone_number="+33699999999",  # pyright: ignore
        ),
        voice_id="test",
        active_agent_id="intake",
    )

    async def _post(_call: CallStateModel) -> None:
        pass

    async def _tts(_text: str) -> None:
        pass

    plugin = TeamAwarePlugin(
        call=call,
        client=object(),  # type: ignore[arg-type]
        post_callback=_post,
        scheduler=object(),  # type: ignore[arg-type]
        tts_callback=_tts,
        tts_client=object(),  # type: ignore[arg-type]
    )

    await plugin.handoff_to_agent(
        target_agent_id="specialist",
        reason="Ok",
        summary="Done",
        customer_response="Even doorverbinden.",
    )

    assert audit_calls == []


def test_team_chat_context_includes_fragment() -> None:
    team = TeamModel(
        enabled=True,
        agents=[
            TeamAgentModel(
                id="intake",
                name="Intake",
                role=AgentRoleEnum.TRIAGE,
                description="x",
                entry_point=True,
                prompt_addon="Kort en bondig.",
                chat_system_fragment="Fragmentregel voor intake.",
                handoff_to=[],
            ),
        ],
    )
    focus, fragment = team_chat_context(team, None)
    assert "Intake" in focus
    assert "Kort en bondig." in focus
    assert "Fragmentregel voor intake." in fragment


def test_compliance_blocks_send_sms_by_default() -> None:
    agent = TeamAgentModel(
        id="c",
        name="Compliance",
        role=AgentRoleEnum.COMPLIANCE,
        description="x",
        handoff_to=[],
    )
    blocked = effective_tool_blacklist_for_agent(agent)
    assert "send_sms" in blocked


def test_compliance_allow_send_sms_policy_override() -> None:
    agent = TeamAgentModel(
        id="c",
        name="Compliance",
        role=AgentRoleEnum.COMPLIANCE,
        description="x",
        policy=TeamAgentPolicyModel(allow_send_sms=True),
        handoff_to=[],
    )
    blocked = effective_tool_blacklist_for_agent(agent)
    assert "send_sms" not in blocked


def test_per_agent_tool_blacklist_merged_on_call() -> None:
    team = TeamModel(
        enabled=True,
        agents=[
            TeamAgentModel(
                id="intake",
                name="Intake",
                role=AgentRoleEnum.TRIAGE,
                description="x",
                entry_point=True,
                tool_blacklist=["send_sms"],
                handoff_to=[],
            ),
        ],
    )
    call = CallStateModel(
        initiate=CallInitiateModel(
            agent_phone_number="+33612345678",  # pyright: ignore
            bot_company="C",
            bot_name="B",
            phone_number="+33611111111",  # pyright: ignore
        ),
        voice_id="t",
    )
    merged = merge_team_tool_blacklist(team, call, {"end_call"})
    assert merged == {"end_call", "send_sms"}


def test_team_model_rejects_unknown_tool_in_blacklist() -> None:
    with pytest.raises(ValidationError):
        TeamAgentModel(
            id="a",
            name="A",
            role=AgentRoleEnum.TRIAGE,
            description="x",
            tool_blacklist=["not_a_real_tool"],
            handoff_to=[],
        )


def test_system_prompt_addon_alias_maps_to_prompt_addon() -> None:
    agent = TeamAgentModel.model_validate(
        {
            "id": "a",
            "name": "A",
            "role": "triage",
            "description": "d",
            "system_prompt_addon": "legacy addon",
            "handoff_to": [],
        }
    )
    assert agent.prompt_addon == "legacy addon"