import ctypes
import io
import json
from pathlib import Path
import tempfile
import unittest

from askpaw.presentation import fit_geometry, live_thread, normalize_models
from askpaw.selection import INPUT, send_copy


class RegressionTests(unittest.TestCase):
    def test_old_oversized_geometry_is_clamped_to_work_area(self):
        x,y,w,h = fit_geometry([0,0,1280,680], [1200,800,900,1000])
        self.assertLessEqual(w, 1256)
        self.assertLessEqual(h, 656)
        self.assertGreaterEqual(x, 8)
        self.assertGreaterEqual(y, 8)
        self.assertLessEqual(x+w, 1272)
        self.assertLessEqual(y+h, 672)

    def test_negative_coordinate_monitor_preserves_work_area(self):
        x,y,w,h = fit_geometry([-1280,0,1280,720], [-1200,50,360,540])
        self.assertEqual([x,y,w,h], [-1200,50,360,540])

    def test_demo_becomes_live_without_canned_history(self):
        example = {"id":"example", "quote":"原文", "source":"教材", "messages":[{"role":"assistant","text":"示例回答"}],"demo":True}
        real = live_thread(example)
        self.assertFalse(real["demo"])
        self.assertEqual(real["quote"], "原文")
        self.assertEqual(real["messages"], [])
        self.assertNotEqual(real["id"], example["id"])
        self.assertTrue(example["demo"])

    def test_model_catalog_handles_both_documented_and_standard_shape(self):
        self.assertEqual(normalize_models({"models":[{"slug":"a","display_name":"Model A","visibility":"list"},{"slug":"hidden","visibility":"hidden"}]}), [{"slug":"a","name":"Model A"}])
        self.assertEqual(normalize_models({"data":[{"id":"returned-by-server"}]}), [{"slug":"returned-by-server","name":"returned-by-server"}])
        self.assertEqual(normalize_models({}), [])

    def test_copy_sends_balanced_keys_and_correct_win64_struct(self):
        self.assertEqual(ctypes.sizeof(INPUT), 40)
        class Sender:
            def __call__(self, count, events, size):
                self.values = [(e.ki.wVk,e.ki.dwFlags) for e in events]
                return count
        class Fake:
            SendInput = Sender()
        api = Fake()
        self.assertTrue(send_copy(api))
        self.assertEqual(api.SendInput.values, [(0x11,0),(0x43,0),(0x43,2),(0x11,2)])


class DesktopFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        runtime = Path(__file__).resolve().parents[1]/"runtime"
        if runtime.exists():
            os.environ["QT_PLUGIN_PATH"] = str(runtime/"Library"/"plugins")
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(runtime/"Library"/"plugins"/"platforms")
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_connected_restart_loads_models_and_demo_can_send_real_question(self):
        from PyQt5.QtTest import QTest
        from askpaw.storage import Store
        from askpaw.ui_v2 import Window
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/"qa-temp") as temp:
            store = Store(Path(temp))
            window = Window(store, smoke=True)
            captured = []
            class FakeHTTP:
                def open(self, url, data, headers, **kwargs):
                    request = json.loads(data)
                    captured.append(request)
                    events = [{"type":"response.output_text.delta","delta":"测试服务返回的答案"},{"type":"response.completed"}]
                    return io.BytesIO("".join("data: "+json.dumps(e)+"\n\n" for e in events).encode())
            class FakeAuth:
                def status(self): return {"connected":True,"sharing":True}
                def models(self): return [{"slug":"fake-model","name":"测试模型"}]
                def http(self): return FakeHTTP()
                def access_token(self): return "test-token-never-saved"
            window.auth = FakeAuth()
            window.restore_connection()
            for _ in range(100):
                QTest.qWait(10)
                if not window.model_worker:
                    break
            self.assertEqual(len(window.models_catalog),1)
            self.assertEqual(store.data["settings"]["model"], "fake-model")
            self.assertIn("可以提问", window.connection_state)
            window.demo()
            window.prompt.setPlainText("这是真实的新问题")
            window.send_message()
            for _ in range(100):
                QTest.qWait(10)
                if not window.chat_worker:
                    break
            self.assertFalse(window.thread["demo"])
            self.assertEqual(len(captured),1)
            self.assertEqual(len(captured[0]["input"]),1)
            self.assertNotIn("预先写好的示例", json.dumps(captured[0],ensure_ascii=False))
            self.assertEqual(window.thread["messages"][-1]["text"],"测试服务返回的答案")
            self.assertTrue(window.verified)
            self.assertGreaterEqual(len(store.data["threads"]),1)
            QTest.qWait(20)
            self.assertFalse(window.jobs)
            def network_failure():
                raise RuntimeError("测试网络失败")
            window.auth.models = network_failure
            window.load_models()
            for _ in range(100):
                QTest.qWait(10)
                if not window.model_worker:
                    break
            self.assertIn("读取模型失败", window.connection_state)
            self.assertIn("测试网络失败", window.account_detail.text())
            self.assertEqual(window.models_catalog, [])
            QTest.qWait(20)
            window.quitting = True
            window.close()


if __name__ == "__main__":
    unittest.main()
