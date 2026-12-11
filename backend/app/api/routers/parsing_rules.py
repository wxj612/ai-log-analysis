from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, write_audit
from app.api.utils import apply_patch, dumps
from app.db.session import get_session
from app.models.assets import LogSource, ParsingRule, User
from app.schemas.rules import (
    ParsedPreviewItem,
    ParsingRuleCreate,
    ParsingRuleRead,
    ParsingRuleTestRequest,
    ParsingRuleTestResponse,
    ParsingRuleUpdate,
)
from app.services.parser import LogParser, RuleSpec

router = APIRouter(prefix="/parsing-rules", tags=["parsing-rules"])


@router.get("", response_model=list[ParsingRuleRead])
async def list_rules(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[ParsingRule]:
    return list(await session.scalars(select(ParsingRule).order_by(ParsingRule.id)))


@router.post("/test", response_model=ParsingRuleTestResponse)
async def test_rule(
    payload: ParsingRuleTestRequest,
    _: User = Depends(get_current_user),
) -> ParsingRuleTestResponse:
    spec = RuleSpec(
        code="preview",
        kind=payload.kind,
        pattern=payload.pattern,
        timestamp_format=payload.timestamp_format,
        level_mapping=payload.level_mapping,
        continuation_pattern=payload.continuation_pattern,
    )
    entries = LogParser(spec).parse(payload.sample_text)
    preview = [
        ParsedPreviewItem(
            ts=e.ts,
            level=e.level,
            source=e.source,
            message=e.message[:2000],
            raw_text=e.raw_text[:2000],
            is_parsed=e.is_parsed,
        )
        for e in entries[:200]
    ]
    return ParsingRuleTestResponse(
        total_entries=len(entries),
        parsed_entries=sum(1 for e in entries if e.is_parsed),
        entries=preview,
    )


@router.post("", response_model=ParsingRuleRead, status_code=status.HTTP_201_CREATED)
async def create_rule(
    payload: ParsingRuleCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ParsingRule:
    exists = await session.scalar(select(ParsingRule).where(ParsingRule.code == payload.code))
    if exists is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="规则标识已存在")
    rule = ParsingRule(
        code=payload.code,
        name=payload.name,
        kind=payload.kind,
        pattern=payload.pattern,
        timestamp_format=payload.timestamp_format,
        level_mapping=dumps(payload.level_mapping),
        continuation_pattern=payload.continuation_pattern,
        is_builtin=False,
    )
    session.add(rule)
    await session.flush()
    await write_audit(session, current_user, "create_parsing_rule", "parsing_rule", payload.code)
    await session.commit()
    return rule


@router.patch("/{rule_id}", response_model=ParsingRuleRead)
async def update_rule(
    rule_id: int,
    payload: ParsingRuleUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ParsingRule:
    rule = await session.get(ParsingRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="解析规则不存在")
    level_mapping = payload.level_mapping
    apply_patch(rule, payload.model_copy(update={"level_mapping": None}))
    if level_mapping is not None:
        rule.level_mapping = dumps(level_mapping)
    await write_audit(session, current_user, "update_parsing_rule", "parsing_rule", str(rule_id))
    await session.commit()
    return rule


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(
    rule_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    rule = await session.get(ParsingRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="解析规则不存在")
    if rule.is_builtin:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="内置规则不可删除")
    in_use = await session.scalar(select(LogSource.id).where(LogSource.rule_id == rule_id).limit(1))
    if in_use is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该规则已被日志源引用，无法删除")
    await session.delete(rule)
    await write_audit(session, current_user, "delete_parsing_rule", "parsing_rule", str(rule_id))
    await session.commit()
