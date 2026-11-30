"""停机预约领域服务：成组预约、逐台回单、时段冲突与测量/领机互斥。

业务要点：
- 值班员在设备运维发起成组预约，逐台生成停机回单；检定组按已获同意的停机时段接手现场检定。
- 同一仪器同一日期的已确认时段互相冲突；冲突只影响当事仪器，不妨碍其他仪器的独立预约。
- 现场测量与保养领机互斥：测量中的仪器不可领机，已入库的仪器不可再接测量。
- 同批次重复提交不多占已订好的停机时间，只给仍空着的仪器重约。
- 停机回单只适用东站指名的仪器及其负责的检定组，西站同型号测量点没有办理资格。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

ELIGIBLE_STATION = "东站"


def _parse_slot(slot: str) -> tuple[int, int]:
    """把 HH:MM-HH:MM 解析成分钟区间，便于重叠判断。"""
    parts = str(slot or "").strip().split("-")
    if len(parts) != 2:
        raise ValueError("停机时段格式应为 HH:MM-HH:MM")

    def _to_minutes(text: str) -> int:
        hh, mm = text.strip().split(":")
        return int(hh) * 60 + int(mm)

    try:
        start, end = _to_minutes(parts[0]), _to_minutes(parts[1])
    except (ValueError, AttributeError):
        raise ValueError("停机时段格式应为 HH:MM-HH:MM") from None
    if start >= end:
        raise ValueError("停机时段开始必须早于结束")
    return start, end


def _slots_overlap(first: str, second: str) -> bool:
    try:
        a_start, a_end = _parse_slot(first)
        b_start, b_end = _parse_slot(second)
    except ValueError:
        return False
    return a_start < b_end and b_start < a_end


class DowntimeBookingService(BaseModuleService):
    MODULE = "downtime_booking"
    ENTITY = "预约回单"
    OPERATION_TERM = "确认时段"
    LIST_FIELDS = ["回单编号", "仪器名称", "所属站点", "负责检定组", "停机日期", "停机时段", "预约类型", "批次号"]
    REQUIRED_FIELDS = ["仪器名称", "所属站点", "负责检定组", "停机日期", "停机时段", "预约类型"]
    STATUS_ORDER = ["待确认", "已确认", "已办结", "已取消"]
    ACTION_RULES = {"确认时段": "已确认", "办结回单": "已办结", "取消预约": "已取消"}
    NEGATIVE_ACTIONS = ["取消预约"]

    # ---- 基础查询 ----

    def _instrument(self, name: str) -> dict[str, Any] | None:
        for row in store.rows("instrument"):
            if row.get("仪器名称") == name:
                return row
        return None

    def check_eligibility(self, instrument_name: str, station: str, group: str) -> str | None:
        """校验办理资格；返回 None 表示可办理，否则返回拒绝原因。"""
        instrument = self._instrument(instrument_name)
        if instrument is None:
            return f"仪器「{instrument_name}」未在仪器管理登记"
        location = str(instrument.get("安装位置", ""))
        if ELIGIBLE_STATION not in location:
            return f"「{instrument_name}」不是{ELIGIBLE_STATION}指名的仪器，同型号测量点没有办理资格"
        if station and station != ELIGIBLE_STATION:
            return f"停机回单只在{ELIGIBLE_STATION}办理，{station}没有办理资格"
        owner_group = str(instrument.get("负责检定组", ""))
        if group and owner_group and group != owner_group:
            return f"「{instrument_name}」由{owner_group}负责，{group}没有办理资格"
        return None

    def _next_receipt_no(self, date: str) -> str:
        prefix = f"RD-{date.replace('-', '')}"
        seq = sum(
            1 for row in store.rows(self.MODULE)
            if str(row.get("回单编号", "")).startswith(prefix)
        ) + 1
        return f"{prefix}-{seq:03d}"

    def _create_receipt(
        self, *, instrument: str, station: str, group: str,
        date: str, slot: str, kind: str, batch_no: str,
    ) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        entry: dict[str, Any] = {"id": max((int(r.get("id", 0)) for r in rows), default=0) + 1}
        entry.update({
            "回单编号": self._next_receipt_no(date),
            "仪器名称": instrument,
            "所属站点": station,
            "负责检定组": group,
            "停机日期": date,
            "停机时段": slot,
            "预约类型": kind,
            "批次号": batch_no,
        })
        entry["status"] = "待确认"
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry

    # ---- 登记入口 ----

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """通用登记入口同样走资格与时段校验。"""
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        try:
            _parse_slot(str(values.get("停机时段", "")))
        except ValueError as exc:
            return None, [str(exc)]
        reason = self.check_eligibility(
            str(values["仪器名称"]).strip(),
            str(values["所属站点"]).strip(),
            str(values["负责检定组"]).strip(),
        )
        if reason:
            return None, [reason]
        batch_no = str(values.get("批次号") or "").strip() or f"MANUAL-{datetime.now():%Y%m%d}"
        entry = self._create_receipt(
            instrument=str(values["仪器名称"]).strip(),
            station=str(values["所属站点"]).strip(),
            group=str(values["负责检定组"]).strip(),
            date=str(values["停机日期"]).strip(),
            slot=str(values["停机时段"]).strip(),
            kind=str(values["预约类型"]).strip(),
            batch_no=batch_no,
        )
        return entry, []

    def create_group_booking(
        self, *, batch_no: str, station: str, group: str, date: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """成组预约：逐台出回单；同批次已订的仪器跳过不多占，只给仍空着的仪器重约。"""
        date = date or datetime.now().strftime("%Y-%m-%d")
        batch_no = batch_no or f"BATCH-{date.replace('-', '')}"
        results: list[dict[str, Any]] = []
        created = 0
        for item in items:
            name = str(item.get("仪器名称", "")).strip()
            slot = str(item.get("停机时段", "")).strip()
            if not name or not slot:
                results.append({"仪器名称": name or "未填写", "结果": "拒绝", "原因": "缺少仪器名称或停机时段"})
                continue
            try:
                _parse_slot(slot)
            except ValueError as exc:
                results.append({"仪器名称": name, "结果": "拒绝", "原因": str(exc)})
                continue
            existing = self._active_batch_receipt(batch_no, name)
            if existing is not None:
                results.append({
                    "仪器名称": name, "结果": "跳过",
                    "原因": "本批次已有有效回单，不多占已订好的停机时间",
                    "回单": existing,
                })
                continue
            reason = self.check_eligibility(name, station, group)
            if reason:
                results.append({"仪器名称": name, "结果": "拒绝", "原因": reason})
                continue
            receipt = self._create_receipt(
                instrument=name, station=station, group=group,
                date=date, slot=slot, kind="停机预约", batch_no=batch_no,
            )
            created += 1
            results.append({"仪器名称": name, "结果": "已登记", "原因": "", "回单": receipt})
        return {"批次号": batch_no, "停机日期": date, "新增回单": created, "结果列表": results}

    def _active_batch_receipt(self, batch_no: str, instrument_name: str) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if (
                row.get("批次号") == batch_no
                and row.get("仪器名称") == instrument_name
                and row.get("status") != "已取消"
            ):
                return row
        return None

    def submit_continue_measurement(
        self, *, instrument: str, station: str, group: str, date: str, slot: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """检定员提交续测预约；与停机预约重叠时先各自办理，确认时段时再判冲突。"""
        missing = [
            label for label, value in (
                ("仪器名称", instrument), ("所属站点", station),
                ("负责检定组", group), ("停机日期", date), ("停机时段", slot),
            ) if not value
        ]
        if missing:
            return None, f"缺少必填字段：{'、'.join(missing)}"
        try:
            _parse_slot(slot)
        except ValueError as exc:
            return None, str(exc)
        reason = self.check_eligibility(instrument, station, group)
        if reason:
            return None, reason
        for row in store.rows(self.MODULE):
            if (
                row.get("仪器名称") == instrument
                and row.get("预约类型") == "续测预约"
                and row.get("status") in ("待确认", "已确认")
            ):
                return row, f"{instrument}已有在办理续测回单{row.get('回单编号')}，本次提交按重复请求处理"
        batch_no = f"CONT-{date.replace('-', '')}-{instrument}"
        receipt = self._create_receipt(
            instrument=instrument, station=station, group=group,
            date=date, slot=slot, kind="续测预约", batch_no=batch_no,
        )
        return receipt, f"{instrument}续测预约已登记，等待确认时段"

    # ---- 回单动作 ----

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "确认时段":
            return self._confirm_slot(entry)
        if action == "办结回单":
            if entry.get("status") != "已确认":
                return None, "只有已确认的回单才能办结"
            entry["status"] = "已办结"
            entry["pending"] = False
            return entry, f"回单{entry.get('回单编号')}已办结"
        if action == "取消预约":
            if entry.get("status") in ("已办结", "已取消"):
                return None, f"回单已{entry.get('status')}，无需再取消"
            entry["status"] = "已取消"
            entry["pending"] = False
            entry["abnormal"] = False
            return entry, "预约已取消，时段已释放，可重新安排"
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    def _confirm_slot(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") != "待确认":
            return None, f"回单当前为「{entry.get('status')}」，不能确认时段"
        instrument = self._instrument(str(entry.get("仪器名称", "")))
        if instrument is not None:
            state = str(instrument.get("仪器状态", ""))
            if entry.get("预约类型") == "停机预约" and state == "测量中":
                return None, "仪器正在现场测量，保养领机与现场测量互斥，暂不能确认停机"
            if entry.get("预约类型") == "续测预约" and state == "已入库":
                return None, "仪器已入库，不可再接现场测量"
        conflict = self._find_conflict(entry)
        if conflict is not None:
            entry["abnormal"] = True
            return None, (
                f"与已确认的{conflict.get('预约类型')}回单{conflict.get('回单编号')}"
                f"（{conflict.get('停机时段')}）时段冲突，请改约或取消；其余仪器预约不受影响"
            )
        entry["status"] = "已确认"
        entry["abnormal"] = False
        return entry, f"{entry.get('仪器名称')}的{entry.get('预约类型')}时段已确认"

    def _find_conflict(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if row is entry or row.get("status") != "已确认":
                continue
            if row.get("仪器名称") != entry.get("仪器名称"):
                continue
            if row.get("停机日期") != entry.get("停机日期"):
                continue
            if _slots_overlap(str(row.get("停机时段", "")), str(entry.get("停机时段", ""))):
                return row
        return None

    def reschedule(self, entry_id: int, date: str, slot: str) -> tuple[dict[str, Any] | None, str]:
        """改约：释放原时段，回到待确认，重新走冲突校验。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") in ("已办结", "已取消"):
            return None, f"回单已{entry.get('status')}，不能改约"
        if not date or not slot:
            return None, "改约需要新的停机日期和停机时段"
        try:
            _parse_slot(slot)
        except ValueError as exc:
            return None, str(exc)
        entry["停机日期"] = date
        entry["停机时段"] = slot
        entry["status"] = "待确认"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, f"已改约至{date} {slot}，原时段已释放，请重新确认时段"

    # ---- 双边看板 ----

    def board(self) -> dict[str, Any]:
        """运维与检定各自可办理的项目，以及互斥状态和时段占用。"""
        rows = store.rows(self.MODULE)
        ops_items = [
            row for row in rows
            if row.get("预约类型") == "停机预约" and row.get("status") in ("待确认", "已确认")
        ]
        cal_items = [
            {**row, "续用结论": self._continuable_conclusion(row)}
            for row in rows
            if row.get("预约类型") == "续测预约" and row.get("status") in ("待确认", "已确认")
        ]
        mutex = []
        for inst in store.rows("instrument"):
            state = str(inst.get("仪器状态", "")) or "正常"
            hint = ""
            if state == "测量中":
                hint = "正在现场测量，保养领机暂不可办理"
            elif state == "已入库":
                hint = "已入库，不可再接现场测量"
            mutex.append({"仪器名称": inst.get("仪器名称"), "仪器状态": state, "提示": hint})
        occupied = [
            {
                "仪器名称": row.get("仪器名称"),
                "停机日期": row.get("停机日期"),
                "停机时段": row.get("停机时段"),
                "预约类型": row.get("预约类型"),
                "回单编号": row.get("回单编号"),
            }
            for row in rows if row.get("status") == "已确认"
        ]
        return {
            "运维可办理": ops_items,
            "检定可办理": cal_items,
            "仪器互斥状态": mutex,
            "时段占用": occupied,
        }

    def _continuable_conclusion(self, receipt: dict[str, Any]) -> str:
        instrument = self._instrument(str(receipt.get("仪器名称", "")))
        if instrument is not None and str(instrument.get("仪器状态", "")) == "已入库":
            return "仪器已入库，午前读数不可续用"
        conflict = self._find_conflict(receipt)
        if conflict is not None:
            return f"被{conflict.get('预约类型')}回单{conflict.get('回单编号')}占用，午前读数暂不可续用"
        return "时段空闲，午前读数可续用"
