import json,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from main import Store,LocalServer

class StorageTests(unittest.TestCase):
    def test_roundtrip_and_revisions(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(d)
            seed=store.state()['data']
            seed['tasks']=[{'id':1,'title':'Example','status':'doing'}]
            for i in range(7):
                seed['tasks'][0]['progress']=f'测试 {i}'
                store.save(seed)
            store.preference({'key':'pw-theme','value':'dark'})
            other=Store(d)
            self.assertEqual(other.state()['data']['tasks'][0]['progress'],'测试 6')
            self.assertEqual(other.state()['prefs']['pw-theme'],'dark')
            self.assertEqual(len(other.backups()),5)
            self.assertEqual(json.loads(other.backups()[0]['payload'])['tasks'][0]['progress'],'测试 5')
            with self.assertRaises(ValueError): other.save({'tasks':[]})
            self.assertEqual(other.state()['data']['tasks'][0]['progress'],'测试 6')
            other.daily_backup()
            self.assertEqual(len(list((Path(d)/'backups').glob('*.db'))),1)
    def test_http_permissions(self):
        with tempfile.TemporaryDirectory() as d:
            server=LocalServer(Store(d));threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                url=server.origin+server.prefix+'api/state'
                with self.assertRaises(urllib.error.HTTPError) as err: urllib.request.urlopen(url)
                self.assertEqual(err.exception.code,403)
                req=urllib.request.Request(url,headers={'X-Workspace-Client':'desktop-v1'})
                with urllib.request.urlopen(req) as r: self.assertEqual(len(json.load(r)['data']['tasks']),20)
                req=urllib.request.Request(url,headers={'X-Workspace-Client':'desktop-v1','Origin':'https://example.com'})
                with self.assertRaises(urllib.error.HTTPError) as err: urllib.request.urlopen(req)
                self.assertEqual(err.exception.code,403)
            finally: server.shutdown();server.server_close()
if __name__=='__main__': unittest.main(verbosity=2)
