import json
from decimal import Decimal, ROUND_HALF_UP

from django.test import TestCase
from django.urls import reverse

from .models import (
    Member, Admin, Machine, SessionRecord, Queue,
    Product, Order, ConsumeRecord, PointsRecord,
)
from .views import charge_ongoing_sessions


def _register(client, username='tester', password='pass123456'):
    return client.post(reverse('register'), {
        'username': username,
        'real_name': '测试用户',
        'phone': '13800138000',
        'password': password,
        'password2': password,
    })


def _login(client, username, password, remember=False):
    return client.post(reverse('login_api'), {
        'username': username,
        'password': password,
        'remember': '1' if remember else '',
    })


def _login_json(client, username, password, remember=False):
    return json.loads(_login(client, username, password, remember).content)


class AuthTestCase(TestCase):
    """登录（AJAX）/ 注册 / 角色权限 功能测试"""

    def test_register_login_logout(self):
        resp = _register(self.client)
        self.assertRedirects(resp, reverse('login'))
        self.assertTrue(Member.objects.filter(username='tester').exists())

        data = _login_json(self.client, 'tester', 'pass123456')
        self.assertTrue(data['ok'])
        self.assertEqual(data['role'], 'member')
        self.assertEqual(data['redirect'], reverse('member_home'))

        resp = self.client.get(reverse('logout'))
        self.assertRedirects(resp, reverse('login'))

    def test_wrong_password(self):
        _register(self.client)
        data = _login_json(self.client, 'tester', 'wrong')
        self.assertFalse(data['ok'])
        self.assertEqual(data['error'], '用户名或密码错误')

    def test_auto_detect_admin(self):
        admin = Admin(username='boss')
        admin.set_password('admin123')
        admin.save()
        data = _login_json(self.client, 'boss', 'admin123')
        self.assertTrue(data['ok'])
        self.assertEqual(data['role'], 'admin')
        self.assertEqual(data['redirect'], reverse('admin_home'))

    def test_member_cannot_access_admin_page(self):
        _register(self.client)
        _login(self.client, 'tester', 'pass123456')
        resp = self.client.get(reverse('admin_home'))
        self.assertRedirects(resp, reverse('login'))

    def test_admin_cannot_access_member_page(self):
        admin = Admin(username='boss')
        admin.set_password('admin123')
        admin.save()
        _login(self.client, 'boss', 'admin123')
        resp = self.client.get(reverse('member_home'))
        self.assertRedirects(resp, reverse('login'))

    def test_frozen_member_cannot_login(self):
        _register(self.client)
        member = Member.objects.get(username='tester')
        member.status = 0
        member.save()
        data = _login_json(self.client, 'tester', 'pass123456')
        self.assertFalse(data['ok'])
        self.assertEqual(data['error'], '该账号已被冻结，请联系管理员')

    def test_register_validation(self):
        resp = self.client.post(reverse('register'), {
            'username': 'tester', 'password': '123', 'password2': '123',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '至少 6 位')


class BusinessTestCase(TestCase):
    """上机 / 下机结算 / 排队 业务测试"""

    def _member(self, username='m1', balance='50'):
        m = Member.objects.create(username=username, balance=Decimal(balance))
        m.set_password('pass123456')
        m.save()
        return m

    def setUp(self):
        self.m1 = self._member('m1', '50')
        self.a1 = Machine.objects.create(machine_no='A01', area='大厅', price_per_hour=Decimal('4'))
        self.a2 = Machine.objects.create(machine_no='A02', area='大厅', price_per_hour=Decimal('4'))
        _login(self.client, 'm1', 'pass123456')

    def test_session_start_and_end(self):
        resp = self.client.post(reverse('session_start'), {'machine_id': self.a1.id})
        self.assertTrue(resp.json()['ok'])
        self.a1.refresh_from_db()
        self.assertEqual(self.a1.status, 1)

        # 已有进行中上机 → 拒绝
        resp = self.client.post(reverse('session_start'), {'machine_id': self.a2.id})
        self.assertFalse(resp.json()['ok'])

        # 下机结算
        resp = self.client.post(reverse('session_end'))
        self.assertTrue(resp.json()['ok'])
        self.a1.refresh_from_db()
        self.assertEqual(self.a1.status, 0)
        self.assertEqual(SessionRecord.objects.filter(status='进行中').count(), 0)

    def test_session_start_no_balance(self):
        self.m1.balance = Decimal('0')
        self.m1.save()
        resp = self.client.post(reverse('session_start'), {'machine_id': self.a1.id})
        self.assertFalse(resp.json()['ok'])

    def test_queue_join_cancel(self):
        Machine.objects.all().update(status=1)  # 占满
        resp = self.client.post(reverse('queue_join'))
        self.assertTrue(resp.json()['ok'])
        self.assertEqual(Queue.objects.filter(status='排队中').count(), 1)

        resp = self.client.post(reverse('queue_join'))  # 重复排队拒绝
        self.assertFalse(resp.json()['ok'])

        resp = self.client.post(reverse('queue_cancel'))
        self.assertTrue(resp.json()['ok'])
        self.assertEqual(Queue.objects.filter(status='排队中').count(), 0)

    def test_queue_auto_assign(self):
        # m1 占 A01，A02 也占满 → m2 排队
        self.a2.status = 1
        self.a2.save()
        self.client.post(reverse('session_start'), {'machine_id': self.a1.id})

        m2 = self._member('m2', '50')
        _login(self.client, 'm2', 'pass123456')
        self.client.post(reverse('queue_join'))

        # m1 下机 → A01 释放 → 自动分配给 m2
        _login(self.client, 'm1', 'pass123456')
        self.client.post(reverse('session_end'))

        self.assertEqual(Queue.objects.filter(member=m2, status='已上机').count(), 1)
        self.assertEqual(SessionRecord.objects.filter(member=m2, status='进行中').count(), 1)

    def test_admin_recharge(self):
        admin = Admin(username='boss')
        admin.set_password('admin123')
        admin.save()
        _login(self.client, 'boss', 'admin123')
        resp = self.client.post(reverse('admin_members'), {
            'action': 'recharge', 'member_id': self.m1.id, 'amount': '20',
        })
        self.assertEqual(resp.status_code, 200)
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.balance, Decimal('70.00'))
        self.assertEqual(self.m1.points, 20)


class MallTestCase(TestCase):
    """商品商城：余额 / 积分购买 业务测试"""

    def _member(self, username='m1', balance='50', points=100):
        m = Member.objects.create(username=username, balance=Decimal(balance), points=points)
        m.set_password('pass123456')
        m.save()
        return m

    def setUp(self):
        self.m1 = self._member()
        self.product = Product.objects.create(
            name='可乐', price=Decimal('5.00'), points_price=100, stock=10, status=1)
        _login(self.client, 'm1', 'pass123456')

    def test_buy_with_balance(self):
        resp = self.client.post(reverse('member_buy'), {
            'product_id': self.product.id, 'quantity': 2, 'pay_type': '余额',
        })
        self.assertTrue(resp.json()['ok'])
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.balance, Decimal('40.00'))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)
        self.assertEqual(Order.objects.filter(pay_type='余额').count(), 1)
        self.assertEqual(ConsumeRecord.objects.filter(type='商品').count(), 1)

    def test_buy_with_points(self):
        resp = self.client.post(reverse('member_buy'), {
            'product_id': self.product.id, 'quantity': 1, 'pay_type': '积分',
        })
        self.assertTrue(resp.json()['ok'])
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.points, 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 9)
        self.assertEqual(Order.objects.filter(pay_type='积分').count(), 1)
        self.assertEqual(PointsRecord.objects.filter(type='商城消费').count(), 1)

    def test_buy_insufficient_balance(self):
        self.m1.balance = Decimal('3')
        self.m1.save()
        resp = self.client.post(reverse('member_buy'), {
            'product_id': self.product.id, 'quantity': 1, 'pay_type': '余额',
        })
        self.assertFalse(resp.json()['ok'])
        self.assertEqual(Order.objects.count(), 0)

    def test_buy_insufficient_points(self):
        self.m1.points = 50
        self.m1.save()
        resp = self.client.post(reverse('member_buy'), {
            'product_id': self.product.id, 'quantity': 1, 'pay_type': '积分',
        })
        self.assertFalse(resp.json()['ok'])
        self.assertEqual(Order.objects.count(), 0)

    def test_buy_insufficient_stock(self):
        self.product.stock = 0
        self.product.save()
        resp = self.client.post(reverse('member_buy'), {
            'product_id': self.product.id, 'quantity': 1, 'pay_type': '余额',
        })
        self.assertFalse(resp.json()['ok'])
        self.assertEqual(Order.objects.count(), 0)


class BillingTestCase(TestCase):
    """实时扣费定时任务测试"""

    def _member(self, username='m1', balance='50'):
        m = Member.objects.create(username=username, balance=Decimal(balance))
        m.set_password('pass123456')
        m.save()
        return m

    def setUp(self):
        self.m1 = self._member('m1', '50')
        self.a1 = Machine.objects.create(machine_no='A01', area='大厅', price_per_hour=Decimal('4'))
        _login(self.client, 'm1', 'pass123456')

    def _start_session(self):
        self.client.post(reverse('session_start'), {'machine_id': self.a1.id})
        return SessionRecord.objects.get(member=self.m1, status='进行中')

    def test_charge_per_minute(self):
        session = self._start_session()
        charge_ongoing_sessions()
        session.refresh_from_db()
        self.m1.refresh_from_db()

        per_min = (Decimal('4') / Decimal('60')).quantize(Decimal('0.01'), ROUND_HALF_UP)
        self.assertEqual(session.charged_amount, per_min)
        self.assertEqual(self.m1.balance, (Decimal('50') - per_min).quantize(Decimal('0.01'), ROUND_HALF_UP))
        self.assertEqual(ConsumeRecord.objects.filter(type='上机').count(), 1)

    def test_force_end_when_balance_exhausted(self):
        self.m1.balance = Decimal('0.01')
        self.m1.save()
        session = self._start_session()
        charge_ongoing_sessions()

        session.refresh_from_db()
        self.a1.refresh_from_db()
        self.assertEqual(session.status, '余额不足强制下机')
        self.assertEqual(self.a1.status, 0)
        self.assertEqual(ConsumeRecord.objects.filter(type='上机').count(), 0)

    def test_manual_end_no_double_charge(self):
        session = self._start_session()
        charge_ongoing_sessions()
        self.m1.refresh_from_db()
        before = self.m1.balance

        self.client.post(reverse('session_end'))
        session.refresh_from_db()
        self.m1.refresh_from_db()
        self.assertEqual(session.status, '已结算')
        self.assertEqual(self.m1.balance, before)  # 手动下机不再额外扣费

    def test_minutes_left_property(self):
        session = self._start_session()
        self.assertEqual(session.minutes_left, int(Decimal('50') / session.cost_per_minute))
        self.assertTrue(session.cost_per_minute > 0)
