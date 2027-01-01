"""Independent concurrency/security checks; all data and provider responses are synthetic."""
import json, os, threading, time, unittest
from datetime import date
from urllib.request import Request
from urllib.error import HTTPError
from unittest.mock import patch
import test_integration as suite

class IndependentReview(unittest.TestCase):
    setUp=suite.SecurityRegressions.setUp
    tearDown=suite.SecurityRegressions.tearDown
    client=suite.SecurityRegressions.client
    req=suite.SecurityRegressions.req

    def owner(self):
        c=self.client()
        me=self.req(c,'/api/signup',{'name':'Review Gym','kind':'gym','email':'review@example.invalid','password':'review-password-123!'})
        d=self.server_mod.today(); birthday=d.replace(year=d.year-20).isoformat()
        profile={'name':'Synthetic Review','phone':'+12025550170','birthday':birthday,'joined':d.isoformat(),'consent':True,'schedule':[]}
        cust=self.req(c,'/api/customers',profile)
        self.req(c,'/api/scan',{})
        oid=self.req(c,'/api/dashboard')['outbox'][0]['id']
        return c,me['business']['id'],profile,cust,oid

    def test_prepare_optout_number_change_stale_queue(self):
        c,bid,profile,cust,oid=self.owner()
        prepared=self.req(c,'/api/outbox',{'id':oid,'action':'prepare'})
        self.assertEqual(prepared['phone'],profile['phone'])
        self.req(c,'/api/customers',{**profile,'id':cust['id'],'phone':'+12025550171'},code=400)
        self.req(c,'/api/customers',{**profile,'id':cust['id'],'consent':False})
        self.req(c,'/api/outbox',{'id':oid,'action':'prepare'},code=409)
        with self.server_mod.connect() as conn:
            b=self.server_mod.row(conn,'SELECT * FROM businesses WHERE id=?',(bid,))
            self.assertEqual(self.server_mod.queue(conn,b,cust,'birthday','stale-snapshot','Synthetic stale message'),0)
            self.assertIsNone(conn.execute("SELECT id FROM outbox WHERE occurrence='stale-snapshot'").fetchone())
        self.req(c,'/api/customers',{**profile,'id':cust['id'],'phone':'+12025550171','consent':False})
        self.req(c,'/api/customers',{**profile,'id':cust['id'],'phone':'+12025550171','consent':True})
        self.assertEqual(self.req(c,'/api/dashboard')['customers'][0]['phone'],'+12025550171')

    def test_inflight_reconciliation_blocked_and_recovery(self):
        c,bid,profile,cust,oid=self.owner()
        second=self.client()
        self.req(second,'/api/login',{'email':'review@example.invalid','password':'review-password-123!'})
        with self.server_mod.connect() as conn:
            conn.execute("UPDATE outbox SET state='sending',error=NULL WHERE id=?",(oid,))
        self.req(c,'/api/outbox',{'id':oid,'action':'reconcile_failed','confirm':True},code=409)
        self.server_mod.setup(recover=True)
        self.assertTrue(self.req(c,'/api/dashboard')['outbox'][0]['error'])
        self.req(c,'/api/outbox',{'id':oid,'action':'reconcile_failed','confirm':True})
        env={'WHATSAPP_ENABLE':'1','WHATSAPP_BUSINESS_ID':str(bid),'WHATSAPP_ACCESS_TOKEN':'fake-token','WHATSAPP_PHONE_NUMBER_ID':'123456','WHATSAPP_API_VERSION':'v21.0','WHATSAPP_TEMPLATE_BIRTHDAY':'bday_tpl','WHATSAPP_TEMPLATE_LANGUAGE':'en_US'}
        entered=threading.Event();release=threading.Event();called=[];results={}
        class FakeResponse:
            def __enter__(self):return self
            def __exit__(self,*a):return False
            def read(self):return b'{"messages":[{"id":"synthetic-provider-ref"}]}'
        def fake_send(req,timeout=20):
            called.append(1);entered.set()
            if not release.wait(4):raise RuntimeError('test release missing')
            return FakeResponse()
        def do(client,action,label):
            req=Request(self.url+'/api/outbox',data=json.dumps({'id':oid,'action':action,'confirm':True}).encode(),headers={'Content-Type':'application/json','X-CSRF-Token':client.csrf})
            try:
                with client.open(req,timeout=10) as r:results[label]=r.status
            except HTTPError as e:
                with e:results[label]=e.code
        with patch.dict(os.environ,env,clear=False),patch.object(self.server_mod,'urlopen',side_effect=fake_send):
            t=threading.Thread(target=do,args=(c,'cloud','cloud'));t.start()
            self.assertTrue(entered.wait(3))
            r=threading.Thread(target=do,args=(second,'reconcile_failed','reconcile'));r.start()
            time.sleep(.15);release.set();t.join(8);r.join(8)
            self.assertEqual(results,{'cloud':200,'reconcile':409})
            self.assertEqual(len(called),1)
            self.assertEqual(self.req(c,'/api/dashboard')['outbox'][0]['state'],'sent')

    def test_parallel_login_attempts_reserve_slots(self):
        c=self.client()
        self.req(c,'/api/signup',{'name':'Limit','kind':'gym','email':'limit@example.invalid','password':'correct-password-123!'})
        module=self.server_mod
        start=threading.Barrier(4);release=threading.Event();lock=threading.Lock();entered=0;codes=[]
        original=module.digest
        def slow_digest(*a):
            nonlocal entered
            with lock:entered+=1
            release.wait(4)
            return original(*a)
        def attempt():
            client=self.client();start.wait()
            req=Request(self.url+'/api/login',data=json.dumps({'email':'limit@example.invalid','password':'incorrect-password'}).encode(),headers={'Content-Type':'application/json'})
            try:
                with client.open(req,timeout=10) as r:codes.append(r.status)
            except HTTPError as e:
                with e:codes.append(e.code)
        with patch.object(module,'MAX_LOGIN_PER_ACCOUNT',2),patch.object(module,'digest',side_effect=slow_digest):
            ts=[threading.Thread(target=attempt) for _ in range(4)]
            for t in ts:t.start()
            end=time.time()+3
            while time.time()<end and (entered<2 or len(codes)<2):time.sleep(.05)
            release.set()
            for t in ts:t.join(8)
        self.assertEqual(entered,2)
        self.assertEqual(sorted(codes),[401,401,429,429])

    def test_appointment_privacy_and_last_visit(self):
        from datetime import timedelta
        d=self.server_mod.today()
        today=d.isoformat(); yesterday=(d-timedelta(days=1)).isoformat()
        tomorrow=(d+timedelta(days=1)).isoformat()
        clinic=self.client()
        self.req(clinic,'/api/signup',{'name':'Admin Clinic','kind':'clinic','email':'clinic2@example.invalid','password':'password-12345!'})
        cust=self.req(clinic,'/api/customers',{'name':'Fictional Person','phone':'+12025550179','joined':yesterday,'consent':True})
        appt=self.req(clinic,'/api/appointments',{'customer_id':cust['id'],'title':'PRIVATE TEXT','starts_at':tomorrow+'T09:00','duration_min':30})
        self.assertEqual(appt['title'],'Appointment')
        self.req(clinic,'/api/appointments',{'id':appt['id'],'customer_id':cust['id'],'title':'Appointment','starts_at':tomorrow+'T09:00','duration_min':30,'status':'completed'},code=400)
        self.req(clinic,'/api/chat',{'message':'PRIVATE HEALTH QUESTION'})
        self.assertEqual(self.req(clinic,'/api/dashboard')['chats'],[])
        with self.server_mod.connect() as conn:
            self.assertFalse(conn.execute("SELECT 1 FROM chats WHERE business_id=(SELECT id FROM businesses WHERE email='clinic2@example.invalid')").fetchone())
        # Simulated expired reminder must be refused even before scheduler runs.
        past=self.req(clinic,'/api/appointments',{'customer_id':cust['id'],'starts_at':yesterday+'T09:00','duration_min':30})
        with self.server_mod.connect() as conn:
            bid=conn.execute("SELECT id FROM businesses WHERE email='clinic2@example.invalid'").fetchone()[0]
            oid=conn.execute("INSERT INTO outbox(business_id,customer_id,kind,occurrence,body,created) VALUES(?,?,?,?,?,?)",(bid,cust['id'],'appointment',f"appt:{past['id']}:{past['starts_at']}",'Synthetic expired',self.server_mod.timestamp())).lastrowid
        self.req(clinic,'/api/outbox',{'id':oid,'action':'prepare'},code=409)
        self.assertEqual(next(x['state'] for x in self.req(clinic,'/api/dashboard')['outbox'] if x['id']==oid),'cancelled')
        # Appointment completion, correction and deletion must recompute last_visit.
        self.req(clinic,'/api/appointments',{'id':past['id'],'customer_id':cust['id'],'starts_at':past['starts_at'],'duration_min':30,'status':'completed'})
        self.assertEqual(self.req(clinic,'/api/dashboard')['customers'][0]['last_visit'],yesterday)
        self.req(clinic,'/api/appointments',{'id':past['id'],'customer_id':cust['id'],'starts_at':past['starts_at'],'duration_min':30,'status':'cancelled'})
        self.assertIsNone(self.req(clinic,'/api/dashboard')['customers'][0]['last_visit'])
        self.req(clinic,'/api/appointments',{'id':past['id'],'customer_id':cust['id'],'starts_at':past['starts_at'],'duration_min':30,'status':'completed'})
        self.req(clinic,'/api/appointment/delete',{'id':past['id']})
        self.assertIsNone(self.req(clinic,'/api/dashboard')['customers'][0]['last_visit'])
        coach=self.client()
        self.req(coach,'/api/signup',{'name':'Review Coaching','kind':'coaching','email':'coach2@example.invalid','password':'password-12345!'})
        student=self.req(coach,'/api/customers',{'name':'Synthetic Student','phone':'+12025550178','joined':(d-timedelta(days=4)).isoformat(),'consent':True})
        self.req(coach,'/api/attendance',{'id':student['id'],'day':yesterday,'status':'present'})
        prev=self.req(coach,'/api/appointments',{'customer_id':student['id'],'starts_at':(d-timedelta(days=2)).isoformat()+'T09:00','duration_min':30,'status':'completed'})
        self.assertEqual(self.req(coach,'/api/dashboard')['customers'][0]['last_visit'],yesterday)
        self.req(coach,'/api/attendance',{'id':student['id'],'day':yesterday,'status':'off'})
        self.assertEqual(self.req(coach,'/api/dashboard')['customers'][0]['last_visit'],(d-timedelta(days=2)).isoformat())
        self.req(coach,'/api/appointment/delete',{'id':prev['id']})
        self.assertIsNone(self.req(coach,'/api/dashboard')['customers'][0]['last_visit'])

if __name__=='__main__':unittest.main(verbosity=2)
