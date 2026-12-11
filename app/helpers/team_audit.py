"""
Enterprise-auditstub voor team-handoffs.

Productie-implementatie kan hier naar SIEM, immutable ledger of CRM-notities schrijven.
"""

from app.helpers.logging import logger
from app.models.call import CallStateModel
from app.models.team import HandoffRecordModel


async def record_team_handoff(
    call: CallStateModel,
    record: HandoffRecordModel,
    *,
    team_name: str,
) -> None:
    """
    Stub: logt gestructureerd en laat ruimte voor async export naar compliance-backend.
    """
    logger.info(
        "team_audit_handoff",
        team_name=team_name,
        call_id=str(call.call_id),
        from_agent_id=record.from_agent_id,
        to_agent_id=record.to_agent_id,
        reason_length=len(record.reason),
        summary_length=len(record.summary),
        at=record.at.isoformat(),
    )