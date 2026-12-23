"""Run: python -m unittest -v test_app (requires httpx)."""
import unittest,tempfile,re
from pathlib import Path
from unittest.mock import patch
from starlette.testclient import TestClient
import app as kp

class PortalTest(unittest.TestCase):
    def test_complete_workflow(self):
        with tempfile.TemporaryDirectory() as d, patch.object(kp,'DB',Path(d)/'test.sqlite3'):
            kp.init_db()
            with kp.db() as c: c.execute("INSERT INTO users(name,phone,password,role,status,created) VALUES(?,?,?,'admin','active',?)",(kp.ADMIN_NAME,kp.ADMIN_PHONE,kp.password_hash('testadmin123'),kp.now()))
            member=TestClient(kp.app); admin=TestClient(kp.app); anon=TestClient(kp.app)
            def send(client,path,values,source=None):
                r=client.get(source or path); self.assertEqual(r.status_code,200)
                csrf=re.search(r'name="csrf" value="([^"]+)"',r.text).group(1)
                return client.post(path,data=dict(values,csrf=csrf),follow_redirects=False)
            self.assertEqual(anon.get('/').status_code,200)
            self.assertEqual(anon.get('/admin',follow_redirects=False).status_code,303)
            self.assertEqual(anon.post('/member/claim',data={'gift':'bronze'}).status_code,403)
            data={'name':'Test Karigar','phone':'9876543210','trade':'Electrician','area':'Deoghar','referral':'','password':'member123','confirm':'member123','consent':'yes'}
            r=send(member,'/auth/register',data); self.assertEqual(r.status_code,303); r=member.get('/member/registered'); self.assertIn('wa.me/917004837998',r.text); self.assertNotIn('member123',r.text)
            self.assertIn('awaiting shop verification',member.get('/member').text)
            self.assertEqual(send(admin,'/auth/admin-login',{'phone':kp.ADMIN_PHONE,'password':'testadmin123'}).status_code,303)
            self.assertEqual(send(member,'/member/claim',{'gift':'bronze'},'/member').status_code,400)
            self.assertEqual(send(admin,'/admin/member-status',{'id':2,'status':'active'},'/admin').status_code,303)
            self.assertEqual(send(member,'/admin/purchase',{'phone':data['phone']},'/member').status_code,403)
            purchase={'phone':data['phone'],'category':'electrical','invoice':'INV-01','amount':'100000'}
            self.assertEqual(send(admin,'/admin/purchase',purchase,'/admin').status_code,303)
            self.assertEqual(send(admin,'/admin/purchase',purchase,'/admin').status_code,400)
            self.assertEqual(send(member,'/member/claim',{'gift':'bronze'},'/member').status_code,303)
            with kp.db() as c: self.assertEqual(c.execute('SELECT points FROM users WHERE id=2').fetchone()[0],300)
            self.assertEqual(send(admin,'/admin/claim',{'id':1,'status':'rejected'},'/admin').status_code,303)
            self.assertEqual(send(admin,'/admin/claim',{'id':1,'status':'rejected'},'/admin').status_code,400)
            with kp.db() as c: self.assertEqual(tuple(c.execute('SELECT points,earned FROM users WHERE id=2').fetchone()),(800,800))
            self.assertEqual(send(member,'/member/claim',{'gift':'bronze'},'/member').status_code,303)
            self.assertEqual(send(admin,'/admin/claim',{'id':2,'status':'approved'},'/admin').status_code,303)
            self.assertEqual(send(admin,'/admin/claim',{'id':2,'status':'fulfilled'},'/admin').status_code,303)
            self.assertEqual(send(anon,'/auth/forgot',{'phone':data['phone']}).status_code,200)
            r=send(admin,'/admin/reset',{'id':1,'verified':'yes'},'/admin'); self.assertEqual(r.status_code,200)
            code=re.search(r'class="reset-code">([^<]+)',r.text).group(1)
            new={'phone':data['phone'],'code':code,'password':'newpassword123','confirm':'newpassword123'}
            self.assertEqual(send(anon,'/auth/reset',new).status_code,200)
            self.assertEqual(send(anon,'/auth/reset',new).status_code,400)
            self.assertEqual(member.get('/member',follow_redirects=False).status_code,303)
            self.assertEqual(send(member,'/auth/login',{'phone':data['phone'],'password':'newpassword123'}).status_code,303)
            self.assertIn('Hello, Test Karigar',member.get('/member').text)
            self.assertIn('Test Karigar',admin.get('/admin/export').text)
            # Catalogue seeded into the real database and points based on actual sale (not MRP).
            with kp.db() as c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM products').fetchone()[0],6523)
                product=c.execute("SELECT id FROM products WHERE code='M511110301' AND brand='Astral Pipes'").fetchone()[0]
                initial=c.execute('SELECT points FROM users WHERE id=2').fetchone()[0]
            self.assertIn('M511110301',member.get('/catalog?q=M511110301').text)
            self.assertEqual(anon.get('/admin/whatsapp',follow_redirects=False).status_code,303)
            self.assertIn('WhatsApp message log',admin.get('/admin/whatsapp').text)
            for qty,invoice,gain in [('10','CEM-10',5),('25','CEM-25',10)]:
                self.assertEqual(send(admin,'/admin/purchase',{'phone':data['phone'],'category':'cement','invoice':invoice,'amount':qty},'/admin').status_code,303)
                initial+=gain
                with kp.db() as c: self.assertEqual(c.execute('SELECT points FROM users WHERE id=2').fetchone()[0],initial)
            cp={'phone':data['phone'],'product_id':product,'invoice':'PROD-01','qty':'4','amount':'1200'}
            self.assertEqual(send(admin,'/admin/catalog-purchase',cp,f'/admin/catalog/{product}').status_code,303)
            self.assertEqual(send(admin,'/admin/catalog-purchase',cp,f'/admin/catalog/{product}').status_code,400)
            with kp.db() as c:
                self.assertEqual(c.execute('SELECT points FROM users WHERE id=2').fetchone()[0],initial+12)
                self.assertEqual(c.execute('SELECT net_paise,points FROM purchases WHERE invoice=?',('PROD-01',)).fetchone()[:],(120000,12))
                notif=c.execute("SELECT * FROM whatsapp_outbox WHERE event='New registration'").fetchone()
                self.assertEqual(notif['mobile'],data['phone']);self.assertEqual(notif['status'],'queued')
                self.assertNotIn('member123',notif['details']); self.assertNotIn(code,notif['details'])
                nid=notif['id']
            self.assertEqual(send(admin,'/admin/outbox',{'id':nid,'mode':'manual','verified':'yes'},'/admin/whatsapp').status_code,303)
            with kp.db() as c: self.assertEqual(c.execute('SELECT status FROM whatsapp_outbox WHERE id=?',(nid,)).fetchone()[0],'manual_recorded')
            # Simulate provider acceptance without a real WhatsApp call.
            with patch.object(kp.notifications,'configured',return_value=True),patch.object(kp.notifications,'send',return_value=('accepted','test-provider-id')):
                self.assertTrue(kp.deliver_one())
            with kp.db() as c: self.assertEqual(c.execute("SELECT COUNT(*) FROM whatsapp_outbox WHERE status='accepted'").fetchone()[0],1)
            # Admin-side registration must not replace the admin session.
            data2=dict(data,phone='9876543211',name='Second Test')
            self.assertEqual(send(admin,'/admin/register-member',data2,'/admin').status_code,303)
            self.assertIn('Second Test',admin.get('/admin').text)

            self.assertEqual(anon.get('/admin/export').status_code,403)
            self.assertEqual(send(admin,'/admin/password',{'old':'testadmin123','new':'newadmin123','confirm':'newadmin123'},'/admin').status_code,303)
            self.assertEqual(admin.get('/admin',follow_redirects=False).status_code,303)
            self.assertEqual(send(admin,'/auth/admin-login',{'phone':kp.ADMIN_PHONE,'password':'newadmin123'}).status_code,303)
            with kp.db() as c: self.assertNotIn('newpassword123',c.execute('SELECT password FROM users WHERE id=2').fetchone()[0])

    def test_browser_setup_and_restart(self):
        with tempfile.TemporaryDirectory() as d, patch.object(kp,'DB',Path(d)/'test.sqlite3'), patch.object(kp,'SETUP_KEY','private-test-key'), patch.object(kp,'local_client',return_value=True):
            kp.init_db()
            c=TestClient(kp.app)
            self.assertEqual(c.get('/setup?key=wrong').status_code,403)
            r=c.get('/setup?key=private-test-key')
            self.assertEqual(r.status_code,200); csrf=re.search(r'name="csrf" value="([^"]+)"',r.text).group(1)
            self.assertEqual(c.post('/setup',data={'csrf':csrf,'setup_key':'private-test-key','password':'testpassword','confirm':'testpassword'},follow_redirects=False).status_code,303)
            self.assertEqual(c.get('/setup?key=private-test-key').status_code,403)
            kp.init_db() # simulate restart / idempotent migration
            with kp.db() as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM products').fetchone()[0],6523)
                self.assertEqual(conn.execute("SELECT count(*) FROM users WHERE role='admin'").fetchone()[0],1)
            # Missing cookie POST establishes a fresh session and presents recovery instructions.
            clean=TestClient(kp.app); r=clean.post('/auth/login',data={'csrf':'stale','phone':'9876543210','password':'abc'})
            self.assertEqual(r.status_code,403);self.assertIn('kp_session',r.cookies);self.assertIn('Session refreshed',r.text)

if __name__=='__main__': unittest.main()
