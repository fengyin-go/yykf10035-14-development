"""停机预约专用接口：成组预约、续测登记、改约与双边看板。"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import SERVICES

router = APIRouter(prefix="/api/downtime", tags=["停机预约"])


class GroupBookingItem(BaseModel):
    仪器名称: str = ""
    停机时段: str = ""


class GroupBookingPayload(BaseModel):
    批次号: str = ""
    所属站点: str = "东站"
    负责检定组: str = ""
    停机日期: str = ""
    items: list[GroupBookingItem] = Field(default_factory=list)


class ContinuePayload(BaseModel):
    仪器名称: str = ""
    所属站点: str = "东站"
    负责检定组: str = ""
    停机日期: str = ""
    停机时段: str = ""


class ReschedulePayload(BaseModel):
    停机日期: str = ""
    停机时段: str = ""


def _service():
    return SERVICES["downtime_booking"]


@router.post("/group-booking")
def group_booking(payload: GroupBookingPayload) -> dict:
    """值班员在设备运维发起成组预约：逐台出回单；同批次重复提交不多占已订时段。"""
    station = payload.所属站点.strip()
    group = payload.负责检定组.strip()
    date = payload.停机日期.strip()
    if not (station and group and date):
        return {"ok": False, "message": "所属站点、负责检定组、停机日期均为必填", "data": None}
    if not payload.items:
        return {"ok": False, "message": "成组预约至少需要一台仪器", "data": None}
    result = _service().create_group_booking(
        batch_no=payload.批次号.strip(),
        station=station,
        group=group,
        date=date,
        items=[item.model_dump() for item in payload.items],
    )
    return {"ok": True, "message": f"成组预约完成：新增{result['新增回单']}台回单", "data": result}


@router.post("/continue-measurement")
def continue_measurement(payload: ContinuePayload) -> dict:
    """检定员为仪器提交续测预约；与停机预约重叠时先各自办理，确认时再判冲突。"""
    receipt, message = _service().submit_continue_measurement(
        instrument=payload.仪器名称.strip(),
        station=payload.所属站点.strip(),
        group=payload.负责检定组.strip(),
        date=payload.停机日期.strip(),
        slot=payload.停机时段.strip(),
    )
    return {"ok": receipt is not None, "message": message, "entry": receipt}


@router.post("/{entry_id}/reschedule")
def reschedule(entry_id: int, payload: ReschedulePayload) -> dict:
    """改约停机时段：释放原时段，回到待确认重新走冲突校验。"""
    entry, message = _service().reschedule(
        entry_id, payload.停机日期.strip(), payload.停机时段.strip())
    return {"ok": entry is not None, "message": message, "entry": entry}


@router.get("/board")
def board() -> dict:
    """双边看板：运维与检定各自可办理的项目、互斥状态和时段占用。"""
    return {"ok": True, "board": _service().board()}
