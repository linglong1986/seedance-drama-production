import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from g7_revision import compare


class RevisionDialogueTests(unittest.TestCase):
    def test_mixed_action_rows(self):
        header = "【动作与对白时间轴】\n"
        original = header + "1–2秒 提包后轻声向小夏｜田荃台词（轻声）：{好。} 小夏点头。"
        revised = header + "1–2秒 田荃，梯脚现场，重音给「好」。　{好。}"
        self.assertEqual(compare(original, revised)["differences"], [])
        for old, new in [("田荃", "小夏"), ("2秒", "3秒"), ("{好。}", "{好！}")]:
            with self.subTest(change=new):
                self.assertEqual(len(compare(original, revised.replace(old, new))["differences"]), 1)
        with self.assertRaises(ValueError):
            compare(original, revised + " 小夏：{走。}")
