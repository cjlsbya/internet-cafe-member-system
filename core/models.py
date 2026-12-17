"""网咖会员管理系统 —— 数据模型（10 张业务表）

与 docs/需求与数据库设计.md 第 6 节一一对应。
表名、字段名均与设计文档保持一致（通过 db_table / 字段名对应 member_id 等）。
密码统一使用 Django 自带的 make_password / check_password 加盐哈希存储。
"""
from decimal import Decimal, ROUND_HALF_UP

from django.db import models
from django.contrib.auth.hashers import make_password, check_password


# ==================== 枚举常量 ====================
class MachineArea(models.TextChoices):
    """机位区域"""
    HALL = '大厅', '大厅'
    ROOM = '包间', '包间'
    ESPORTS = '电竞区', '电竞区'


class MachineStatus(models.IntegerChoices):
    """机位状态"""
    IDLE = 0, '空闲'
    IN_USE = 1, '使用中'
    MAINTENANCE = 2, '维护'


class MemberStatus(models.IntegerChoices):
    """会员状态"""
    FROZEN = 0, '冻结'
    NORMAL = 1, '正常'


class ProductStatus(models.IntegerChoices):
    """商品状态"""
    OFF = 0, '下架'
    ON = 1, '上架'


class SessionSource(models.TextChoices):
    """上机来源"""
    DIRECT = '直接上机', '直接上机'
    QUEUE = '排队上机', '排队上机'


class SessionStatus(models.TextChoices):
    """上机记录状态"""
    ONGOING = '进行中', '进行中'
    SETTLED = '已结算', '已结算'
    FORCE_END = '余额不足强制下机', '余额不足强制下机'


class ConsumeType(models.TextChoices):
    """余额消费类型"""
    SESSION = '上机', '上机'
    PRODUCT = '商品', '商品'


class PayType(models.TextChoices):
    """订单支付方式"""
    BALANCE = '余额', '余额'
    POINTS = '积分', '积分'


class PointsType(models.TextChoices):
    """积分变动类型"""
    RECHARGE = '充值赠送', '充值赠送'
    MALL = '商城消费', '商城消费'


class QueueStatus(models.TextChoices):
    """排队状态"""
    WAITING = '排队中', '排队中'
    ASSIGNED = '已上机', '已上机'
    CANCELLED = '已取消', '已取消'


# ==================== 6.1 管理员表 ====================
class Admin(models.Model):
    username = models.CharField('登录名', max_length=50, unique=True)
    password_hash = models.CharField('密码哈希', max_length=255)
    real_name = models.CharField('姓名', max_length=50, blank=True, default='')
    phone = models.CharField('手机号', max_length=20, blank=True, default='')
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'admin'
        verbose_name = '管理员'
        verbose_name_plural = verbose_name

    def set_password(self, raw_password):
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password):
        return check_password(raw_password, self.password_hash)

    def __str__(self):
        return self.username


# ==================== 6.2 会员表 ====================
class Member(models.Model):
    username = models.CharField('登录名', max_length=50, unique=True)
    password_hash = models.CharField('密码哈希', max_length=255)
    real_name = models.CharField('姓名', max_length=50, blank=True, default='')
    phone = models.CharField('手机号', max_length=20, blank=True, default='')
    balance = models.DecimalField('余额（元）', max_digits=10, decimal_places=2, default=0)
    points = models.IntegerField('积分', default=0)
    status = models.SmallIntegerField('状态', choices=MemberStatus.choices, default=MemberStatus.NORMAL)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'member'
        verbose_name = '会员'
        verbose_name_plural = verbose_name

    def set_password(self, raw_password):
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password):
        return check_password(raw_password, self.password_hash)

    @property
    def is_frozen(self):
        return self.status == MemberStatus.FROZEN

    def __str__(self):
        return self.username


# ==================== 6.3 机位表 ====================
class Machine(models.Model):
    machine_no = models.CharField('机位号', max_length=20, unique=True)
    area = models.CharField('区域', max_length=20, choices=MachineArea.choices)
    price_per_hour = models.DecimalField('单价（元/时）', max_digits=10, decimal_places=2)
    status = models.SmallIntegerField('状态', choices=MachineStatus.choices, default=MachineStatus.IDLE)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'machine'
        verbose_name = '机位'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f'{self.machine_no}（{self.area}）'


# ==================== 6.4 上机记录表 ====================
class SessionRecord(models.Model):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='sessions', verbose_name='会员')
    machine = models.ForeignKey(Machine, on_delete=models.CASCADE, related_name='sessions', verbose_name='机位')
    start_time = models.DateTimeField('上机时间')
    end_time = models.DateTimeField('下机时间', null=True, blank=True)
    charged_amount = models.DecimalField('已实时扣费累计', max_digits=10, decimal_places=2, default=0)
    source = models.CharField('来源', max_length=20, choices=SessionSource.choices, default=SessionSource.DIRECT)
    status = models.CharField('状态', max_length=20, choices=SessionStatus.choices, default=SessionStatus.ONGOING)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'session_record'
        verbose_name = '上机记录'
        verbose_name_plural = verbose_name

    @property
    def cost_per_minute(self):
        """每分钟扣费金额 = 单价 ÷ 60（按分四舍五入）。"""
        return (self.machine.price_per_hour / Decimal('60')).quantize(Decimal('0.01'), ROUND_HALF_UP)

    @property
    def minutes_left(self):
        """剩余余额还能支撑的分钟数（不足 1 分钟按 0 计）。"""
        per_min = self.cost_per_minute
        if per_min <= 0:
            return 0
        return int(self.member.balance / per_min)

    def __str__(self):
        return f'{self.member_id} - {self.machine_id}'


# ==================== 6.5 充值流水表 ====================
class RechargeRecord(models.Model):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='recharges', verbose_name='会员')
    amount = models.DecimalField('充值金额', max_digits=10, decimal_places=2)
    points_earned = models.IntegerField('赠送积分', default=0)
    operator = models.ForeignKey(Admin, on_delete=models.CASCADE, related_name='recharges', verbose_name='操作管理员')
    created_at = models.DateTimeField('充值时间', auto_now_add=True)

    class Meta:
        db_table = 'recharge_record'
        verbose_name = '充值流水'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f'{self.member_id} +{self.amount}'


# ==================== 6.6 余额消费流水表 ====================
class ConsumeRecord(models.Model):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='consumes', verbose_name='会员')
    amount = models.DecimalField('消费金额', max_digits=10, decimal_places=2)
    type = models.CharField('类型', max_length=20, choices=ConsumeType.choices)
    related_id = models.IntegerField('关联记录 id', null=True, blank=True)
    created_at = models.DateTimeField('消费时间', auto_now_add=True)

    class Meta:
        db_table = 'consume_record'
        verbose_name = '余额消费流水'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f'{self.member_id} -{self.amount} ({self.type})'


# ==================== 6.7 商品表 ====================
class Product(models.Model):
    name = models.CharField('商品名', max_length=100)
    price = models.DecimalField('余额价（元）', max_digits=10, decimal_places=2)
    points_price = models.IntegerField('积分价')
    stock = models.IntegerField('库存', default=0)
    status = models.SmallIntegerField('状态', choices=ProductStatus.choices, default=ProductStatus.ON)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'product'
        verbose_name = '商品'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.name


# ==================== 6.8 商品订单表 ====================
class Order(models.Model):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='orders', verbose_name='会员')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='orders', verbose_name='商品')
    quantity = models.IntegerField('数量', default=1)
    pay_type = models.CharField('支付方式', max_length=10, choices=PayType.choices)
    amount = models.DecimalField('余额支付金额', max_digits=10, decimal_places=2, null=True, blank=True)
    points_cost = models.IntegerField('积分支付积分', null=True, blank=True)
    created_at = models.DateTimeField('下单时间', auto_now_add=True)

    class Meta:
        db_table = 'order'
        verbose_name = '商品订单'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f'{self.member_id} 买 {self.product_id}'


# ==================== 6.9 积分明细表 ====================
class PointsRecord(models.Model):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='points_records', verbose_name='会员')
    change = models.IntegerField('变动值（正负）')
    type = models.CharField('类型', max_length=20, choices=PointsType.choices)
    related_id = models.IntegerField('关联记录 id', null=True, blank=True)
    created_at = models.DateTimeField('时间', auto_now_add=True)

    class Meta:
        db_table = 'points_record'
        verbose_name = '积分明细'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f'{self.member_id} {self.change:+d}'


# ==================== 6.10 排队记录表 ====================
class Queue(models.Model):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='queues', verbose_name='会员')
    queue_no = models.IntegerField('排队号')
    status = models.CharField('状态', max_length=20, choices=QueueStatus.choices, default=QueueStatus.WAITING)
    joined_at = models.DateTimeField('入队时间', auto_now_add=True)
    assigned_at = models.DateTimeField('分配上机时间', null=True, blank=True)

    class Meta:
        db_table = 'queue'
        verbose_name = '排队记录'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f'{self.queue_no}号 - {self.member_id}'
