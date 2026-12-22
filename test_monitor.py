"""Run with: python3 -m unittest. Uses no network, no model and no real account."""
import asyncio
import threading
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import common
import dashboard
import monitor

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)  # a Tuesday


class Calculations(unittest.TestCase):
    def test_heatmap_puts_today_last_and_labels_match(self):
        now = NOW.astimezone()
        today = now.replace(hour=0, minute=30)
        grid = common.build_heatmap([today.isoformat(), "not a date", "2020-01-01 00:00:00"], now)
        self.assertEqual(grid[6][0], 1)
        self.assertEqual(sum(map(sum, grid)), 1)
        self.assertEqual(common.day_labels(NOW), ["Wed", "Thu", "Fri", "Sat", "Sun", "Mon", "Tue"])

    def test_times_without_a_zone_are_utc(self):
        self.assertEqual(
            common.build_heatmap(["2026-12-22T08:15:00"], NOW),
            common.build_heatmap(["2026-12-22T08:15:00+00:00"], NOW),
        )

    def test_heatmap_columns_line_up(self):
        from rich.text import Text
        for count in (0, 1, 4, 8, 15, 50):
            lines = Text.from_markup(monitor.render_heatmap([[count] * 24] * 7)).plain.split("\n")
            self.assertEqual({len(line) for line in lines[1:]}, {4 + 24})
            self.assertEqual(lines[0][4 + 22:4 + 24], "22")

    def test_openrouter_details_are_nested(self):
        info = common.openrouter_key_info({"data": {"usage": 1.5, "limit": 10, "label": "k"}})
        self.assertEqual(info, {"usage": 1.5, "limit": 10, "label": "k"})

    def test_missing_progress_file(self):
        self.assertEqual(common.count_lines("/no/such/file"), 0)


class Screens(unittest.TestCase):
    def test_speed_test_runs_once_and_not_on_the_ui_thread(self):
        threads = []

        def fake_speed():
            threads.append(threading.current_thread())
            return {"tps": 40.0, "tokens": 100, "time": 2.5}

        async def run():
            app = monitor.TokenMonitorApp()
            async with app.run_test() as pilot:
                await app.workers.wait_for_complete()
                app.update_panels()
                app.update_panels()
                await pilot.pause()
                self.assertEqual(len(threads), 1)
                self.assertEqual(app.tps_data["tps"], 40.0)
                await pilot.press("r")
                await app.workers.wait_for_complete()
                self.assertEqual(len(threads), 2)

        with patch.object(monitor, "get_tps", fake_speed), patch.object(monitor, "load_activity", lambda: []):
            asyncio.run(run())
        self.assertNotIn(threading.main_thread(), threads)

    def test_dashboard_does_not_claim_unchecked_logins(self):
        with patch.object(dashboard, "load_activity", lambda: []), \
             patch.object(dashboard, "get_system_status", lambda: {"runner_alive": False, "forge_healthy": False}), \
             dashboard.console.capture() as out:
            dashboard.render_dashboard()
        self.assertIn("STOPPED", out.get())
        self.assertNotIn("VALID", out.get())


if __name__ == "__main__":
    unittest.main()
