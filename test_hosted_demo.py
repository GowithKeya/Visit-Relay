"""Verify only an explicitly isolated, pre-seeded loopback demo database."""
import os, unittest
from urllib.parse import urlparse
if os.environ.get('VISITRELAY_TEST')!='1' or os.environ.get('VISITRELAY_MODE')!='demo' or os.environ.get('VERCEL') or urlparse(os.environ.get('DATABASE_URL','')).hostname not in ('127.0.0.1','localhost','::1'):
    raise RuntimeError('Refusing non-disposable demo test')
os.environ.update(VISITRELAY_ORIGIN='https://demo.visitrelay.example.invalid',VISITRELAY_RATE_SECRET='synthetic-test-'+'r'*40,VISITRELAY_SIGNUP_ENABLED='1')
import app, postgres_store
O=os.environ['VISITRELAY_ORIGIN']
class Demo(unittest.TestCase):
    def test_all_nine_demo_logins(self):
        for name,kind in [('demo','gym'),('cafe','cafe'),('salon','salon'),('yoga','yoga'),('coaching','coaching'),('spa','spa'),('pet','pet_grooming'),('restaurant','restaurant'),('clinic','clinic')]:
            c=app.app.test_client()
            r=c.post('/api/login',base_url=O,headers={'Origin':O},json={'email':name+'@visitrelay.invalid','password':'VisitRelay-Demo-2027!'})
            self.assertEqual(r.status_code,200,r.json)
            self.assertEqual(r.json['business']['kind'],kind)
            dash=c.get('/api/dashboard',base_url=O).json
            self.assertEqual(len(dash['customers']),100 if kind=='gym' else 30)
            self.assertFalse(dash['provider_ready'])
            self.assertTrue(dash['demo'])
            self.assertIn('SYNTHETIC DEMO',c.get('/',base_url=O).get_data(as_text=True))
            self.assertEqual(c.post('/api/customers',base_url=O,headers={'Origin':O,'X-CSRF-Token':r.json['csrf']},json={}).status_code,403)
            if kind=='clinic': self.assertTrue(all(not x['notes'] for x in dash['customers']))
        r=c.post('/api/signup',base_url=O,headers={'Origin':O},json={'name':'Not allowed','email':'owner@example.invalid','password':'Synthetic-password!','kind':'gym'})
        self.assertEqual(r.status_code,403)
        with postgres_store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM businesses').fetchone()[0],9)
            self.assertGreater(db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0],10000)
        os.environ['VISITRELAY_MODE']='production'
        try:
            with self.assertRaises(RuntimeError): postgres_store.migrate()
        finally: os.environ['VISITRELAY_MODE']='demo'
if __name__=='__main__': unittest.main()
