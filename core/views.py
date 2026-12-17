import re
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone

from .models import (
    Member, Admin, Machine, SessionRecord, RechargeRecord,
    ConsumeRecord, Product, Order, PointsRecord, Queue,
)
from .decorators import current_member, current_admin, member_required, admin_required

PHONE_RE = re.compile(r'^1[3-9]\d{9}$')
CENT = Decimal('0.01')


# ==================== 认证 ====================
def _authenticate(username, password):
    admin = Admin.objects.filter(username=username).first()
    if admin and admin.check_password(password):
        return 'admin', admin
    member = Member.objects.filter(username=username).first()
    if member and member.check_password(password):
        if member.is_frozen:
            return None, '该账号已被冻结，请联系管理员'
        return 'member', member
    return None, '用户名或密码错误'


def _establish_session(request, role, user, remember=False):
    request.session['role'] = role
    request.session['uid'] = user.id
    request.session['username'] = user.username
    request.session.set_expiry(30 * 24 * 3600 if remember else 0)


def _home_url(role):
    return reverse('admin_home' if role == 'admin' else 'member_home')


def login_view(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        remember = request.POST.get('remember') in ('1', 'true', 'on')
        role, user = _authenticate(username, password)
        if role is None:
            return render(request, 'login.html', {'error': user, 'username': username})
        _establish_session(request, role, user, remember=remember)
        return redirect(_home_url(role))
    return render(request, 'login.html')


def login_api(request):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '请求方式错误'}, status=405)
    username = request.POST.get('username', '').strip()
    password = request.POST.get('password', '')
    remember = request.POST.get('remember') in ('1', 'true', 'on')
    role, user = _authenticate(username, password)
    if role is None:
        return JsonResponse({'ok': False, 'error': user})
    _establish_session(request, role, user, remember=remember)
    return JsonResponse({'ok': True, 'role': role, 'redirect': _home_url(role)})


def register_view(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        real_name = request.POST.get('real_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        password = request.POST.get('password', '')
        password2 = request.POST.get('password2', '')
        data = {'username': username, 'real_name': real_name, 'phone': phone}

        if not username or not password:
            return render(request, 'register.html', {'error': '用户名和密码不能为空', 'data': data})
        if Member.objects.filter(username=username).exists():
            return render(request, 'register.html', {'error': '该用户名已被注册', 'data': data})
        if len(password) < 6:
            return render(request, 'register.html', {'error': '密码长度至少 6 位', 'data': data})
        if password != password2:
            return render(request, 'register.html', {'error': '两次输入的密码不一致', 'data': data})
        if phone and not PHONE_RE.match(phone):
            return render(request, 'register.html', {'error': '手机号格式不正确', 'data': data})

        member = Member(username=username, real_name=real_name, phone=phone)
        member.set_password(password)
        member.save()
        messages.success(request, '注册成功，请登录')
        return redirect('login')
    return render(request, 'register.html')


def logout_view(request):
    request.session.flush()
    return redirect('login')


# ==================== 上机 / 排队核心逻辑 ====================
def _end_session(session):
    """下机结算：仅收尾（费用已由定时任务按分钟实时扣除），释放机位并触发排队分配。"""
    session.end_time = timezone.now()
    session.status = '已结算'
    session.save()

    machine = session.machine
    machine.status = 0
    machine.save()

    _assign_queue(machine)
    return session.charged_amount


def _force_end(session):
    """余额耗尽强制下机：结束上机记录、释放机位、触发排队分配（不额外扣费）。"""
    session.end_time = timezone.now()
    session.status = '余额不足强制下机'
    session.save()

    machine = session.machine
    machine.status = 0
    machine.save()

    _assign_queue(machine)


def charge_ongoing_sessions():
    """定时任务（每分钟）：对所有「进行中」上机记录按分钟实时扣费。

    余额 >= 1 分钟费用 → 扣 1 分钟，累计 charged_amount 并写消费流水；
    余额 < 1 分钟费用  → 余额耗尽，强制下机（释放机位、触发排队分配）。
    """
    sessions = SessionRecord.objects.filter(status='进行中').select_related('member', 'machine')
    for session in sessions:
        per_min = session.cost_per_minute
        member = session.member
        if member.balance < per_min:
            _force_end(session)
            continue
        with transaction.atomic():
            member.balance = (member.balance - per_min).quantize(CENT, ROUND_HALF_UP)
            member.save()
            session.charged_amount = (session.charged_amount + per_min).quantize(CENT, ROUND_HALF_UP)
            session.save()
            ConsumeRecord.objects.create(
                member=member, amount=per_min, type='上机', related_id=session.id)


def _assign_queue(machine):
    """机位空闲时，把队首会员自动分配上机（余额不足则跳过取消）。"""
    while machine.status == 0:
        q = Queue.objects.filter(status='排队中').order_by('id').first()
        if not q:
            break
        if q.member.balance > 0:
            SessionRecord.objects.create(
                member=q.member, machine=machine, start_time=timezone.now(),
                source='排队上机', status='进行中')
            machine.status = 1
            machine.save()
            q.status = '已上机'
            q.assigned_at = timezone.now()
            q.save()
        else:
            q.status = '已取消'
            q.save()


def _machine_dict(m):
    return {
        'id': m.id, 'machine_no': m.machine_no, 'area': m.area,
        'price_per_hour': str(m.price_per_hour), 'status': m.status,
    }


# ==================== 会员端 ====================
@member_required
def member_home(request):
    member = current_member(request)
    active = SessionRecord.objects.filter(member=member, status='进行中').first()
    queuing = Queue.objects.filter(member=member, status='排队中').first()
    return render(request, 'member_home.html', {
        'member': member, 'active': active, 'queuing': queuing,
    })


@member_required
def member_machines(request):
    return render(request, 'machines.html', {'member': current_member(request)})


@member_required
def machines_status(request):
    """机位状态 + 本人排队号（AJAX 轮询）"""
    member = current_member(request)
    machines = Machine.objects.all().order_by('id')
    queuing = Queue.objects.filter(member=member, status='排队中').first()
    return JsonResponse({
        'machines': [_machine_dict(m) for m in machines],
        'queue_no': queuing.queue_no if queuing else None,
        'queue_count': Queue.objects.filter(status='排队中').count(),
    })


@member_required
def session_start(request):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '请求方式错误'}, status=405)
    member = current_member(request)
    if SessionRecord.objects.filter(member=member, status='进行中').exists():
        return JsonResponse({'ok': False, 'error': '你已有进行中的上机'})
    if Queue.objects.filter(member=member, status='排队中').exists():
        return JsonResponse({'ok': False, 'error': '你正在排队中，请先取消排队'})
    machine = Machine.objects.filter(id=request.POST.get('machine_id'), status=0).first()
    if not machine:
        return JsonResponse({'ok': False, 'error': '该机位不可用'})
    if member.balance <= 0:
        return JsonResponse({'ok': False, 'error': '余额不足，请先充值'})

    SessionRecord.objects.create(
        member=member, machine=machine, start_time=timezone.now(),
        source='直接上机', status='进行中')
    machine.status = 1
    machine.save()
    return JsonResponse({'ok': True})


@member_required
def session_end(request):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '请求方式错误'}, status=405)
    member = current_member(request)
    session = SessionRecord.objects.filter(member=member, status='进行中').first()
    if not session:
        return JsonResponse({'ok': False, 'error': '无进行中的上机'})
    cost = _end_session(session)
    return JsonResponse({'ok': True, 'cost': str(cost)})


@member_required
def queue_join(request):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '请求方式错误'}, status=405)
    member = current_member(request)
    if Queue.objects.filter(member=member, status='排队中').exists():
        return JsonResponse({'ok': False, 'error': '你已在排队中'})
    if SessionRecord.objects.filter(member=member, status='进行中').exists():
        return JsonResponse({'ok': False, 'error': '你正在上机，无需排队'})
    qno = Queue.objects.filter(status='排队中').count() + 1
    Queue.objects.create(member=member, queue_no=qno, status='排队中')
    return JsonResponse({'ok': True, 'queue_no': qno})


@member_required
def queue_cancel(request):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '请求方式错误'}, status=405)
    member = current_member(request)
    Queue.objects.filter(member=member, status='排队中').update(status='已取消')
    return JsonResponse({'ok': True})


@member_required
def my_sessions(request):
    member = current_member(request)
    sessions = SessionRecord.objects.filter(member=member).order_by('-start_time')[:50]
    active = SessionRecord.objects.filter(member=member, status='进行中').first()
    return render(request, 'my_sessions.html', {
        'member': member, 'sessions': sessions, 'active': active,
    })


@member_required
def member_records(request):
    member = current_member(request)
    recharges = RechargeRecord.objects.filter(member=member).order_by('-created_at')[:50]
    consumes = ConsumeRecord.objects.filter(member=member).order_by('-created_at')[:50]
    points = PointsRecord.objects.filter(member=member).order_by('-created_at')[:50]
    return render(request, 'member_records.html', {
        'member': member, 'recharges': recharges, 'consumes': consumes, 'points': points,
    })


@member_required
def profile(request):
    member = current_member(request)
    error = None
    if request.method == 'POST':
        old = request.POST.get('old_password', '')
        new = request.POST.get('new_password', '')
        new2 = request.POST.get('new_password2', '')
        if not member.check_password(old):
            error = '原密码不正确'
        elif len(new) < 6:
            error = '新密码至少 6 位'
        elif new != new2:
            error = '两次输入的新密码不一致'
        else:
            member.set_password(new)
            member.save()
            messages.success(request, '密码修改成功')
            return redirect('profile')
    return render(request, 'profile.html', {'member': member, 'error': error})


# ==================== 商品商城（会员端） ====================
@member_required
def member_mall(request):
    member = current_member(request)
    products = Product.objects.filter(status=1).order_by('id')
    return render(request, 'mall.html', {'member': member, 'products': products})


@member_required
def member_buy(request):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': '请求方式错误'}, status=405)
    member = current_member(request)
    product = Product.objects.filter(id=request.POST.get('product_id'), status=1).first()
    if not product:
        return JsonResponse({'ok': False, 'error': '商品不存在或已下架'})
    try:
        quantity = int(request.POST.get('quantity', '1'))
    except (TypeError, ValueError):
        quantity = 1
    if quantity <= 0:
        return JsonResponse({'ok': False, 'error': '购买数量无效'})
    if product.stock < quantity:
        return JsonResponse({'ok': False, 'error': '库存不足'})

    pay_type = request.POST.get('pay_type', '余额')
    if pay_type == '余额':
        cost = (product.price * quantity).quantize(CENT, ROUND_HALF_UP)
        if member.balance < cost:
            return JsonResponse({'ok': False, 'error': '余额不足，请先充值'})
        with transaction.atomic():
            member.balance = (member.balance - cost).quantize(CENT, ROUND_HALF_UP)
            member.save()
            product.stock -= quantity
            product.save()
            order = Order.objects.create(
                member=member, product=product, quantity=quantity,
                pay_type='余额', amount=cost)
            ConsumeRecord.objects.create(
                member=member, amount=cost, type='商品', related_id=order.id)
        return JsonResponse({'ok': True, 'cost': str(cost)})

    if pay_type == '积分':
        points_cost = product.points_price * quantity
        if member.points < points_cost:
            return JsonResponse({'ok': False, 'error': '积分不足'})
        with transaction.atomic():
            member.points -= points_cost
            member.save()
            product.stock -= quantity
            product.save()
            order = Order.objects.create(
                member=member, product=product, quantity=quantity,
                pay_type='积分', points_cost=points_cost)
            PointsRecord.objects.create(
                member=member, change=-points_cost, type='商城消费', related_id=order.id)
        return JsonResponse({'ok': True, 'points_cost': points_cost})

    return JsonResponse({'ok': False, 'error': '支付方式无效'})


@member_required
def member_orders(request):
    member = current_member(request)
    orders = Order.objects.filter(member=member).order_by('-created_at')[:50]
    return render(request, 'member_orders.html', {'member': member, 'orders': orders})


# ==================== 管理员端 ====================
@admin_required
def admin_home(request):
    today = timezone.now().date()
    machines = Machine.objects.all()
    online = SessionRecord.objects.filter(status='进行中').count()
    machine_used = machines.filter(status=1).count()
    machine_count = machines.count()
    consume_today = ConsumeRecord.objects.filter(created_at__date=today).aggregate(s=Sum('amount'))['s'] or 0
    recharge_today = RechargeRecord.objects.filter(created_at__date=today).aggregate(s=Sum('amount'))['s'] or 0

    # 近 7 日营收趋势
    days, consume_days, recharge_days = [], [], []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        days.append(d.strftime('%m-%d'))
        consume_days.append(float(
            ConsumeRecord.objects.filter(created_at__date=d).aggregate(s=Sum('amount'))['s'] or 0))
        recharge_days.append(float(
            RechargeRecord.objects.filter(created_at__date=d).aggregate(s=Sum('amount'))['s'] or 0))

    # 收入构成（按消费类型）
    consume_by_type = ConsumeRecord.objects.values('type').annotate(total=Sum('amount')).order_by('type')
    consume_types = [c['type'] for c in consume_by_type]
    consume_type_values = [float(c['total']) for c in consume_by_type]

    occupancy_rate = round(machine_used / machine_count * 100, 1) if machine_count else 0
    chart_data = {
        'days': days,
        'consume': consume_days,
        'recharge': recharge_days,
        'types': consume_types,
        'type_values': consume_type_values,
    }

    return render(request, 'admin_home.html', {
        'admin': current_admin(request),
        'member_count': Member.objects.count(),
        'machine_count': machine_count,
        'machine_used': machine_used,
        'online': online,
        'queue_count': Queue.objects.filter(status='排队中').count(),
        'consume_today': consume_today,
        'recharge_today': recharge_today,
        'occupancy_rate': occupancy_rate,
        'chart_data': chart_data,
    })


@admin_required
def admin_members(request):
    error = None
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            username = request.POST.get('username', '').strip()
            real_name = request.POST.get('real_name', '').strip()
            phone = request.POST.get('phone', '').strip()
            password = request.POST.get('password', '')
            if not username or not password:
                error = '用户名和密码不能为空'
            elif Member.objects.filter(username=username).exists():
                error = '该用户名已存在'
            else:
                m = Member(username=username, real_name=real_name, phone=phone)
                m.set_password(password)
                m.save()
        elif action == 'toggle_freeze':
            m = Member.objects.get(id=request.POST.get('member_id'))
            m.status = 0 if m.status == 1 else 1
            m.save()
        elif action == 'recharge':
            m = Member.objects.get(id=request.POST.get('member_id'))
            try:
                amount = Decimal(request.POST.get('amount')).quantize(CENT, ROUND_HALF_UP)
            except Exception:
                amount = Decimal('0')
            if amount <= 0:
                error = '充值金额必须大于 0'
            else:
                with transaction.atomic():
                    m.balance = (m.balance + amount).quantize(CENT, ROUND_HALF_UP)
                    m.points += int(amount)
                    m.save()
                    r = RechargeRecord.objects.create(
                        member=m, amount=amount, points_earned=int(amount),
                        operator=current_admin(request))
                    PointsRecord.objects.create(
                        member=m, change=int(amount), type='充值赠送', related_id=r.id)
    members = Member.objects.all().order_by('-created_at')
    return render(request, 'admin_members.html', {'members': members, 'error': error})


@admin_required
def admin_machines(request):
    error = None
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add':
            machine_no = request.POST.get('machine_no', '').strip()
            area = request.POST.get('area', '大厅')
            price = request.POST.get('price', '0')
            if not machine_no:
                error = '机位号不能为空'
            elif Machine.objects.filter(machine_no=machine_no).exists():
                error = '该机位号已存在'
            else:
                try:
                    price = Decimal(price).quantize(CENT, ROUND_HALF_UP)
                except Exception:
                    price = Decimal('0')
                Machine.objects.create(machine_no=machine_no, area=area, price_per_hour=price)
        elif action == 'toggle':
            m = Machine.objects.get(id=request.POST.get('machine_id'))
            if m.status == 0:
                m.status = 2  # 维护
            elif m.status == 2:
                m.status = 0  # 恢复空闲
            else:
                error = '使用中的机位不能设为维护'
                m = None
            if m:
                m.save()
        elif action == 'delete':
            m = Machine.objects.filter(id=request.POST.get('machine_id')).first()
            if m and m.status != 1:
                m.delete()
            else:
                error = '使用中的机位不能删除'
    machines = Machine.objects.all().order_by('id')
    return render(request, 'admin_machines.html', {'machines': machines, 'error': error})


@admin_required
def admin_sessions(request):
    if request.method == 'POST':
        session = get_object_or_404(SessionRecord, id=request.POST.get('session_id'))
        if session.status == '进行中':
            _end_session(session)
    active = SessionRecord.objects.filter(status='进行中').order_by('-start_time')
    done = SessionRecord.objects.exclude(status='进行中').order_by('-start_time')[:50]
    return render(request, 'admin_sessions.html', {'active': active, 'done': done})


@admin_required
def admin_queue(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        q = get_object_or_404(Queue, id=request.POST.get('queue_id'))
        if action == 'cancel':
            q.status = '已取消'
            q.save()
        elif action == 'assign':
            machine = Machine.objects.filter(id=request.POST.get('machine_id'), status=0).first()
            if machine and q.member.balance > 0:
                SessionRecord.objects.create(
                    member=q.member, machine=machine, start_time=timezone.now(),
                    source='排队上机', status='进行中')
                machine.status = 1
                machine.save()
                q.status = '已上机'
                q.assigned_at = timezone.now()
                q.save()
    queue = Queue.objects.filter(status='排队中').order_by('id')
    machines = Machine.objects.filter(status=0).order_by('id')
    return render(request, 'admin_queue.html', {'queue': queue, 'machines': machines})


@admin_required
def admin_records(request):
    recharges = RechargeRecord.objects.all().order_by('-created_at')[:50]
    consumes = ConsumeRecord.objects.all().order_by('-created_at')[:50]
    return render(request, 'admin_records.html', {'recharges': recharges, 'consumes': consumes})


@admin_required
def admin_products(request):
    error = None
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add':
            name = request.POST.get('name', '').strip()
            if not name:
                error = '商品名不能为空'
            else:
                try:
                    price = Decimal(request.POST.get('price', '0')).quantize(CENT, ROUND_HALF_UP)
                    points_price = int(request.POST.get('points_price', '0'))
                    stock = int(request.POST.get('stock', '0'))
                except Exception:
                    error = '价格、积分或库存格式不正确'
                else:
                    Product.objects.create(
                        name=name, price=price, points_price=points_price,
                        stock=stock, status=1)
        elif action == 'toggle':
            p = Product.objects.filter(id=request.POST.get('product_id')).first()
            if p:
                p.status = 0 if p.status == 1 else 1
                p.save()
        elif action == 'restock':
            p = Product.objects.filter(id=request.POST.get('product_id')).first()
            if p:
                try:
                    stock = int(request.POST.get('stock', '0'))
                except Exception:
                    error = '库存格式不正确'
                else:
                    p.stock = stock
                    p.save()
        elif action == 'delete':
            p = Product.objects.filter(id=request.POST.get('product_id')).first()
            if p:
                p.delete()
    products = Product.objects.all().order_by('id')
    return render(request, 'admin_products.html', {'products': products, 'error': error})
