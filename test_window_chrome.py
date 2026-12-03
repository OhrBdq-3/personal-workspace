import tempfile
import threading
import json
import unittest
import urllib.request
from unittest.mock import patch
from main import Store,LocalServer
from window_chrome import WindowChrome,colorref,attributes

class ChromeTests(unittest.TestCase):
    def test_colorref_and_attributes(self):
        self.assertEqual(colorref('#123456'),0x563412)
        self.assertEqual(attributes('dark')[35],0x242120)
        self.assertEqual(attributes('light')[35],0xffffff)
        self.assertEqual(attributes('dark')[20],1)
        self.assertEqual(attributes('light')[20],0)
    def test_theme_queued_before_native_handle(self):
        c=WindowChrome();c.set_theme('dark')
        self.assertEqual(c.theme,'dark')
        c.hwnd=123
        with patch('window_chrome.apply_windows_chrome') as apply:
            c.set_theme('light');apply.assert_called_once_with(123,'light')
    def test_theme_sync_from_preference_endpoint(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(d);chrome=WindowChrome();server=LocalServer(store,chrome)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                url=server.origin+server.prefix+'api/preference'
                req=urllib.request.Request(url,data=json.dumps({'key':'pw-theme','value':'dark'}).encode(),headers={'X-Workspace-Client':'desktop-v1','Content-Type':'application/json'})
                with urllib.request.urlopen(req) as res:self.assertTrue(json.load(res)['ok'])
                self.assertEqual(chrome.theme,'dark')
                self.assertEqual(Store(d).state()['prefs']['pw-theme'],'dark')
                self.assertEqual(len(store.state()['data']['tasks']),20)
            finally:server.shutdown();server.server_close()
if __name__=='__main__':unittest.main(verbosity=2)
