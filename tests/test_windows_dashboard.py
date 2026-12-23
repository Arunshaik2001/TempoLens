"""Use a separate process so Qt never opens real tracking or sync storage."""
import subprocess
import sys
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == "win32", "Windows dashboard")
class DashboardTests(unittest.TestCase):
    def test_screens(self):
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "smoke"], check=True,
                       cwd=Path(__file__).resolve().parents[1], timeout=40)


if __name__ == "__main__" and sys.argv[1:] == ["smoke"]:
    import os
    import tempfile
    from unittest.mock import patch
    sys.path.insert(0, "apps/windows")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        import app
        from PySide6.QtWidgets import QApplication, QMessageBox
        from PySide6.QtTest import QTest
        qt = QApplication([])
        with patch.object(app,"sample",return_value=None), patch.object(app,"installed",return_value={}):
            w = app.Window()
            w.show()
            try:
                stamp = app.dt.datetime.now()
                w.t.add("app","example.exe"," \u200b ",False,True,3,stamp)
                with patch.object(w,"icon",return_value=app.QIcon()):
                    w.refresh()
                    qt.processEvents()
                    name = w.metrics[(0,None,"app")][0][0]
                    assert name.text()=="Example" and name.width()>=76
                    assert any(item.text()=="E" for item in w.findChildren(app.QLabel))
                assert app.display_name({"id":"", "name":None})=="Unknown app"
                w.s["buckets"].clear()
                w.t.add("app","chrome.exe","Google Chrome",False,True,90,stamp)
                w.t.add("app","chrome.exe","Google Chrome",False,False,30,stamp)
                w.t.add("app","explorer.exe","File Explorer",True,True,120,stamp)
                w.t.add("site","example.test","example.test",False,True,60,stamp)
                w.refresh()
                assert sum(w.chart.values)==90
                assert w.merge.isVisible()
                w.merge.click()
                assert not w.s["merge"]
                w.mode.setCurrentIndex(2)
                assert sum(w.chart.values)==120
                w.nav.setCurrentRow(1)
                assert w.week.weekday()==0 and w.mode.currentIndex()==0
                w.shift(-1)
                assert w.total.text()==app.duration(0)
                w.nav.setCurrentRow(2)
                assert w.merge.isVisible() and not w.merge.isChecked()
                w.merge.click()
                assert w.s["merge"]
                assert sum(w.chart.values)==90
                w.nav.setCurrentRow(0)
                assert w.mode.currentIndex()==2
                w.server.peers["remote"] = dict(name="Test",platform="Mac",buckets={
                    "a":dict(day=stamp.date().isoformat(),hour=stamp.hour,kind="app",id="mac.chrome",
                             name="Chrome",system=False,foreground=10,background=0)})
                w.refresh()
                assert sum(w.chart.values)==130
                assert w.merge.isVisible()
                w.merge.click()
                assert sum(w.chart.values)==130
                w.scope.setCurrentIndex(1)
                assert w.merge.isVisible()
                w.nav.setCurrentRow(2)
                assert w.merge.isVisible()
                w.nav.setCurrentRow(0)
                assert sum(w.chart.values)==120
                w.nav.setCurrentRow(3)
                w.nav.setCurrentRow(4)
                for browser, (ident, _, status) in w.profiles.items():
                    path = Path(tmp) / ident
                    with patch.object(app, "browser_path", return_value=path), patch.object(app.subprocess, "Popen") as launch:
                        w.t.tick(({ident:path},ident,0))
                        w.t.browser[(browser,"test")] = (app.time.monotonic(),dict(tabs=[]))
                        w.update_page(app.time.monotonic())
                        assert status.text().startswith("Connected")
                        w.t.tick(({},"",0))
                        w.update_page(app.time.monotonic())
                        assert status.text()=="Disconnected"
                        assert "#f4bd27" in w.browser_dots[browser].styleSheet()
                        assert (browser,"test") not in w.t.browser
                        assert w.store_buttons[browser].isVisible()
                        w.store_buttons[browser].click()
                        args = launch.call_args.args[0]
                        assert args[0] == str(path)
                        assert args[1].startswith("https://addons.mozilla.org/" if browser == "Firefox" else "https://chromewebstore.google.com/")
                        launch.reset_mock()
                        with patch.object(app, "browser_path", return_value=None):
                            w.store_buttons[browser].click()
                            launch.assert_not_called()
                            assert w.store_buttons[browser].isHidden()
                            assert status.text() == "Not installed"
                w.nav.setCurrentRow(3)
                w.change_kind(1)
                w.search.setText("example")
                w.rule(dict(kind="app",ids=["chrome.exe","mac.chrome"]),"Both")
                assert w.s["modes"]["app:mac.chrome"]=="Both"
                for theme in ("Light","Dark"):
                    w.option("theme",theme)
                    for i in range(len(app.PAGES)):
                        w.nav.setCurrentRow(i)
                        qt.processEvents()
                        assert w.title.text()==app.PAGES[i]
                        assert w.role.isVisible() == (app.PAGES[i]=="Device sync")
                        assert w.pause_control.isVisible() == (app.PAGES[i]=="Settings")
                        assert not w.grab().isNull()
                        if i==4:
                            assert not w.profiles["Firefox"][1].pixmap().isNull()
                            assert w.canvas.dark == (theme=="Dark")
                            assert len(w.canvas.glows)==3
                w.hide()
                qt.processEvents()
                assert not w.canvas.timer.isActive()
                w.show()
                w.nav.setCurrentRow(app.PAGES.index("Device sync"))
                w.role.buttons[1].click()
                assert w.code.isVisible()
                w.nav.setCurrentRow(app.PAGES.index("Settings"))
                assert not w.code.isVisible()
                w.pause_control.click()
                assert w.s["paused"]
                w.pause.click()
                assert not w.s["paused"]
                w.nav.setCurrentRow(0)
                for kind in ("app","site"):
                    for i in range(25):
                        w.t.add(kind,str(i),f"Test {i}",False,True,i+1,stamp)
                w.refresh()
                QTest.qWait(400)
                scroll = w.scroll.verticalScrollBar()
                scroll.setValue(scroll.maximum())
                before = scroll.value()
                def more():
                    return [b for b in w.findChildren(app.QPushButton,"expand") if b.isVisible()]
                assert len(more())==2
                more()[0].click()
                QTest.qWait(450)
                assert scroll.value()>before
                assert more()[0].text().startswith("Show less")
                assert more()[1].text().startswith("Show more")
                original = more()[0]
                w.t.add("app","chrome.exe","Google Chrome",False,True,1,stamp)
                w.refresh()
                assert more()[0] is original
                original.click()
                QTest.qWait(450)
                assert all(b.text().startswith("Show more") for b in more())
                with patch.object(QMessageBox,"question",return_value=QMessageBox.No):
                    w.delete_history()
                    assert w.s["buckets"]
                with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
                    w.delete_history()
                    assert not w.s["buckets"]
                QTest.qWait(500)
            finally:
                w.shutdown()
