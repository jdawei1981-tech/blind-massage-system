"""End-to-end integration tests for the Blind Massage Shop Cloud API."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from api import db
from api.server import dispatch_request


class ShopAPITestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "test_shop.db")
        db.init_db(self.db_path, seed=True)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def request_json(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        return dispatch_request(method=method, raw_path=path, body=body, db_path=self.db_path)

    def test_health_and_seeded_catalog(self) -> None:
        code, res = self.request_json("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])

        code, services = self.request_json("GET", "/api/services")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(services["data"]), 4)

        code, therapists = self.request_json("GET", "/api/therapists")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(therapists["data"]), 3)

        code, rooms = self.request_json("GET", "/api/rooms")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(rooms["data"]), 4)

    def test_full_shop_workflow(self) -> None:
        today = datetime.now().strftime("%Y-%m-%d")

        # 1. 顾客 H5 提交预约
        code, appt_res = self.request_json(
            "POST",
            "/api/appointments",
            {
                "customer_name": "陈女士",
                "customer_phone": "13900008888",
                "service_id": 1,  # 盲人全身推拿 60分钟 88元
                "therapist_id": 1,  # 王师傅
                "scheduled_at": f"{today} 15:30",
                "notes": "肩颈重点按一下",
            },
        )
        self.assertEqual(code, 201)
        appt_id = appt_res["data"]["id"]

        # 2. 技师端查看看板（带无障碍语音播报）
        code, dash_res = self.request_json("GET", f"/api/therapists/1/dashboard?date={today}")
        self.assertEqual(code, 200)
        self.assertEqual(len(dash_res["data"]["upcoming_appointments"]), 1)
        self.assertIn("王师傅您好", dash_res["data"]["speech_text"])

        # 3. 顾客到店，前台一键转开单上钟
        code, order_res = self.request_json("POST", f"/api/appointments/{appt_id}/checkin", {})
        self.assertEqual(code, 201)
        order_id = order_res["data"]["id"]
        self.assertEqual(order_res["data"]["status"], "in_progress")
        self.assertIn("开始计时上钟", order_res["data"]["speech_text"])

        # 4. 技师下钟（加钟 30 分钟：88 + 44 = 132元，40%提成 = 52.8元）
        code, out_res = self.request_json("POST", f"/api/orders/{order_id}/clock-out", {"extra_minutes": 30})
        self.assertEqual(code, 200)
        self.assertEqual(out_res["data"]["total_amount"], 132.0)
        self.assertEqual(out_res["data"]["commission_amount"], 52.8)
        self.assertIn("已下钟", out_res["data"]["speech_text"])

        # 5. 电脑端前台微信收银结账
        code, pay_res = self.request_json("POST", f"/api/orders/{order_id}/pay", {"payment_method": "wechat"})
        self.assertEqual(code, 200)
        self.assertEqual(pay_res["data"]["status"], "paid")

        # 6. 电脑端记一笔门店耗材支出
        code, exp_res = self.request_json(
            "POST",
            "/api/ledger",
            {
                "entry_type": "expense",
                "category": "一次性床单",
                "amount": 20.0,
                "payment_method": "cash",
                "note": "采购20张",
            },
        )
        self.assertEqual(code, 201)

        # 7. 查看每日财务与技师提成报表
        code, report_res = self.request_json("GET", f"/api/reports/daily?date={today}")
        self.assertEqual(code, 200)
        report = report_res["data"]
        self.assertEqual(report["total_income"], 132.0)
        self.assertEqual(report["total_expense"], 20.0)
        self.assertEqual(report["total_commission"], 52.8)
        self.assertEqual(report["net_profit"], 59.2)


if __name__ == "__main__":
    unittest.main()
