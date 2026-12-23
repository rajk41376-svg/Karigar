"""Integration tests for the storefront, quote workflow, access and persistence."""
import re, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from starlette.testclient import TestClient
import app as kp

class StoreTest(unittest.TestCase):
    def test_store_workflow(self):
        with tempfile.TemporaryDirectory() as d, patch.object(kp,'DB',Path(d)/'store.sqlite3'):
            kp.init_db()
            with kp.db() as c:
                c.execute("INSERT INTO users(name,phone,password,role,status,created) VALUES(?,?,?,'admin','active',?)",(kp.ADMIN_NAME,kp.ADMIN_PHONE,kp.password_hash('testadmin123'),kp.now()))
                item=c.execute("SELECT id FROM shop_general WHERE name='PPC cement'").fetchone()[0]
                product=c.execute("SELECT id FROM products WHERE code='M511110301'").fetchone()[0]
            guest, admin, member, stranger = [TestClient(kp.app) for _ in range(4)]
            def submit(client,url,form,source=None):
                r=client.get(source or url); self.assertEqual(r.status_code,200,r.text[:500])
                csrf=re.search(r'name="csrf" value="([^"]+)"',r.text).group(1)
                return client.post(url,data=dict(form,csrf=csrf),follow_redirects=False)
            self.assertIn('Build stronger.',guest.get('/').text)
            self.assertIn('PPC cement',guest.get('/shop?category=building').text)
            self.assertIn('M511110301',guest.get('/catalog?q=M511110301').text)
            self.assertEqual(guest.post('/basket/add',data={'kind':'general','item_id':item}).status_code,403)
            self.assertEqual(submit(guest,'/basket/add',{'kind':'general','item_id':item,'qty':10},'/shop').status_code,303)
            self.assertEqual(submit(guest,'/basket/add',{'kind':'catalog','item_id':product,'qty':2},'/catalog').status_code,303)
            self.assertIn('PPC cement',guest.get('/basket').text)
            self.assertNotIn('PPC cement',stranger.get('/basket').text)
            self.assertEqual(submit(guest,'/basket/update',{'kind':'general','item_id':item,'qty':20},'/basket').status_code,303)
            self.assertEqual(submit(guest,'/basket/add',{'kind':'general','item_id':999999,'qty':2},'/shop').status_code,404)
            self.assertEqual(submit(guest,'/basket/update',{'kind':'general','item_id':item,'qty':0},'/basket').status_code,400)
            data={'name':'Test Customer','phone':'9876543210','address':'Deoghar test site','note':'Please confirm exact brand and delivery','consent':'yes'}
            result=submit(guest,'/checkout',data)
            self.assertEqual(result.status_code,200)
            self.assertIn('Request saved!',result.text)
            self.assertIn('wa.me/917004837998',result.text)
            tracking=re.search(r'class="tracking-code">([^<]+)',result.text).group(1)
            self.assertEqual(len(tracking),32)
            self.assertIn('Your basket is empty',guest.get('/basket').text)
            with kp.db() as c:
                order=c.execute('SELECT * FROM shop_orders').fetchone()
                self.assertEqual(order['tracking_hash'],kp.digest(tracking)); self.assertNotEqual(order['tracking_hash'],tracking)
                self.assertEqual(order['status'],'requested')
                self.assertEqual(c.execute('SELECT qty FROM shop_order_lines WHERE kind="general"').fetchone()[0],20)
                notification=c.execute('SELECT * FROM whatsapp_outbox WHERE event="New shop quote request"').fetchone()
                self.assertIn('PPC cement',notification['details']);self.assertNotIn(tracking,notification['details'])
                self.assertEqual(c.execute('SELECT COUNT(*) FROM ledger').fetchone()[0],0)
            self.assertEqual(submit(stranger,'/orders/track',{'phone':'9999999999','code':tracking}).status_code,404)
            self.assertIn('ST-000001',submit(guest,'/orders/track',{'phone':data['phone'],'code':tracking}).text)
            self.assertEqual(stranger.get('/admin/orders',follow_redirects=False).status_code,303)
            self.assertEqual(stranger.get('/admin/orders/1').status_code,403)
            self.assertEqual(submit(admin,'/auth/admin-login',{'phone':kp.ADMIN_PHONE,'password':'testadmin123'}).status_code,303)
            self.assertIn('Test Customer',admin.get('/admin/orders?q=ST-000001').text)
            self.assertEqual(submit(admin,'/admin/orders/1',{'status':'fulfilled','admin_note':''}).status_code,400)
            self.assertEqual(submit(admin,'/admin/orders/1',{'status':'quoted','amount':'12000.50','admin_note':'Includes delivery'}).status_code,303)
            self.assertIn('12,000.50',submit(guest,'/orders/track',{'phone':data['phone'],'code':tracking}).text)
            self.assertIn('Includes delivery',admin.get('/admin/orders/1').text)
            for state in ('confirmed','fulfilled'):
                self.assertEqual(submit(admin,'/admin/orders/1',{'status':state,'admin_note':'Verified by the shop'}).status_code,303)
            with kp.db() as c:
                self.assertEqual(c.execute('SELECT status FROM shop_orders').fetchone()[0],'fulfilled')
                self.assertEqual(c.execute('SELECT COUNT(*) FROM ledger').fetchone()[0],0)
            # Guest basket survives registration, and authenticated requests are associated with that member.
            self.assertEqual(submit(member,'/basket/add',{'kind':'general','item_id':item,'qty':10},'/shop').status_code,303)
            reg={'name':'Test Member','phone':'9876543211','trade':'Mason / Civil Worker','area':'Deoghar','referral':'','password':'member123','confirm':'member123','consent':'yes'}
            self.assertEqual(submit(member,'/auth/register',reg).status_code,303)
            self.assertIn('PPC cement',member.get('/basket').text)
            self.assertIn('Request saved!',submit(member,'/checkout',{'address':'Site two','note':'','consent':'yes'}).text)
            self.assertIn('ST-000002',member.get('/member/orders').text)
            self.assertNotIn('ST-000001',member.get('/member/orders').text)
            self.assertEqual(member.get('/member/orders/1').status_code,404)
            self.assertEqual(member.get('/member/orders/2').status_code,200)
            self.assertEqual(member.get('/admin/orders/2').status_code,403)
            kp.init_db()
            with kp.db() as c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM products').fetchone()[0],6523)
                self.assertEqual(c.execute('SELECT COUNT(*) FROM shop_orders').fetchone()[0],2)
                self.assertEqual(c.execute('SELECT COUNT(*) FROM shop_general').fetchone()[0],58)
                self.assertEqual(c.execute("SELECT points FROM users WHERE role='member'").fetchone()[0],0)

if __name__=='__main__': unittest.main()
