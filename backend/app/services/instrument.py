"""仪器管理领域服务：仪器检定、校准联动与报废评估。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class InstrumentService(BaseModuleService):
    MODULE = "instrument"
    ENTITY = "仪器"
    OPERATION_TERM = "审核配置"
    LIST_FIELDS = ["仪器名称", "型号规格", "安装位置", "检定日期", "下次检定", "计量单位", "仪器状态", "备注说明"]
    REQUIRED_FIELDS = ["仪器名称", "型号规格", "安装位置"]
    STATUS_ORDER = ["草稿", "待检定", "已配置", "已报废"]
    ACTION_RULES = {"审核配置": "已配置", "送检校准": "待检定", "标记报废": "已报废"}
    NEGATIVE_ACTIONS = ["标记报废"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """送检校准联动停机预约：按逐台预约回单受理或暂停续测。"""
        if action == "审核配置":
            instrument = self.get_entry(entry_id)
            entry, message = super().run_action(entry_id, action)
            if entry is not None and instrument is not None and str(instrument.get("仪器状态", "")) == "测量中":
                instrument["仪器状态"] = "正常"
            return entry, message
        if action != "送检校准":
            return super().run_action(entry_id, action)
        instrument = self.get_entry(entry_id)
        if instrument is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        receipts = [
            r for r in store.rows("downtime_booking")
            if r.get("仪器名称") == instrument.get("仪器名称")
            and r.get("预约类型") == "续测预约"
            and r.get("status") not in ("已取消", "已办结")
        ]
        if not receipts:
            # 没有续测回单的仪器保持原有送检流程
            return super().run_action(entry_id, action)
        if str(instrument.get("仪器状态", "")) == "已入库":
            return None, "仪器已入库，不可再接现场测量，续测暂停"
        confirmed = [r for r in receipts if r.get("status") == "已确认"]
        if not confirmed:
            for r in receipts:
                r["abnormal"] = True
            return None, "续测回单尚未确认时段，送检校准暂停；请先在停机预约中确认时段或改约"
        receipt = confirmed[0]
        entry, message = super().run_action(entry_id, action)
        if entry is not None:
            receipt["status"] = "已办结"
            receipt["pending"] = False
            instrument["仪器状态"] = "测量中"
            message = f"{message}：按回单{receipt.get('回单编号')}受理续测，仪器转入测量中"
        return entry, message

    def get_instruments_by_station(self, station_name: str) -> list[dict[str, Any]]:
        """获取指定站点的仪器清单。"""
        return [
            r for r in store.rows(self.MODULE)
            if station_name in r.get("安装位置", "")
        ]

    def check_calibration_due(self, instrument_id: int) -> dict[str, Any]:
        """检查仪器是否需要送检：上次检定超过检定周期阈值。"""
        instrument = self.get_entry(instrument_id)
        if instrument is None:
            return {"instrument_id": instrument_id, "due": False, "reason": "仪器不存在"}
        import datetime as dt
        from datetime import timedelta
        try:
            cal_date = dt.date.fromisoformat(instrument.get("检定日期", "1970-01-01"))
        except (ValueError, TypeError):
            return {"instrument_id": instrument_id, "due": True, "reason": "检定日期无效"}
        next_due = cal_date + timedelta(days=365)
        today = dt.date.today()
        due = today >= next_due
        return {
            "instrument_id": instrument_id,
            "instrument_name": instrument.get("仪器名称", ""),
            "last_calibration": str(cal_date),
            "next_due": str(next_due),
            "due": due,
            "days_overdue": (today - next_due).days if due else 0,
        }

    def scan_calibration_due_instruments(self) -> list[dict[str, Any]]:
        """扫描所有需要送检的仪器。"""
        results = []
        for row in store.rows(self.MODULE):
            if row.get("status") not in ("已报废",):
                check = self.check_calibration_due(row["id"])
                if check.get("due"):
                    results.append(check)
        return results

    def link_calibration_result(self, instrument_id: int, cal_result: dict[str, Any]) -> None:
        """将校准结果关联到仪器，更新检定日期。"""
        instrument = self.get_entry(instrument_id)
        if instrument:
            instrument["检定日期"] = datetime.now().strftime("%Y-%m-%d")
            instrument["备注说明"] = f"校准联动:漂移{cal_result.get('avg_drift_pct','?')}%;{instrument.get('备注说明','')}"