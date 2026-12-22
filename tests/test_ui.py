"""Smoke test: every Streamlit page renders without an exception
(skipped when streamlit is not installed)."""
import os
import unittest

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # pragma: no cover - optional dependency
    AppTest = None

UI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui.py")


@unittest.skipIf(AppTest is None, "streamlit is not installed")
class UiSmokeTests(unittest.TestCase):
    def render_all_pages(self, admin: bool) -> list:
        at = AppTest.from_file(UI, default_timeout=60).run()
        self.assertFalse(at.exception, at.exception)
        if admin:
            at.sidebar.selectbox[0].select_index(len(at.sidebar.selectbox[0].options) - 1).run()
        pages = list(at.sidebar.radio[0].options)
        for page in pages:
            at.sidebar.radio[0].set_value(page).run()
            self.assertFalse(at.exception, f"{page}: {at.exception}")
        return pages

    def test_student_pages(self):
        pages = self.render_all_pages(admin=False)
        self.assertGreaterEqual(len(pages), 10)
        self.assertNotIn("👑  مدیریت", pages)

    def test_admin_pages(self):
        self.assertIn("👑  مدیریت", self.render_all_pages(admin=True))

    def test_open_item_details(self):
        at = AppTest.from_file(UI, default_timeout=60).run()
        at.sidebar.radio[0].set_value("🔎  جست‌وجو").run()
        at.button(key="open_" + str(self.first_item_id(at))).click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertTrue(any("پرسش و پاسخ" in m.value for m in at.markdown))

    @staticmethod
    def first_item_id(at) -> int:
        keys = [b.key for b in at.button if b.key and b.key.startswith("open_")]
        return int(keys[0].split("_")[1])


if __name__ == "__main__":
    unittest.main()
