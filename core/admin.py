from django.contrib import admin
from .models import (
    Admin, Member, Machine, SessionRecord, RechargeRecord,
    ConsumeRecord, Product, Order, PointsRecord, Queue,
)


@admin.register(Admin)
class AdminAdmin(admin.ModelAdmin):
    list_display = ('id', 'username', 'real_name', 'phone', 'created_at')
    search_fields = ('username', 'real_name', 'phone')


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ('id', 'username', 'real_name', 'phone', 'balance', 'points', 'status', 'created_at')
    list_filter = ('status',)
    search_fields = ('username', 'real_name', 'phone')


@admin.register(Machine)
class MachineAdmin(admin.ModelAdmin):
    list_display = ('id', 'machine_no', 'area', 'price_per_hour', 'status', 'created_at')
    list_filter = ('area', 'status')
    search_fields = ('machine_no',)


@admin.register(SessionRecord)
class SessionRecordAdmin(admin.ModelAdmin):
    list_display = ('id', 'member', 'machine', 'start_time', 'end_time', 'charged_amount', 'source', 'status')
    list_filter = ('source', 'status')


@admin.register(RechargeRecord)
class RechargeRecordAdmin(admin.ModelAdmin):
    list_display = ('id', 'member', 'amount', 'points_earned', 'operator', 'created_at')


@admin.register(ConsumeRecord)
class ConsumeRecordAdmin(admin.ModelAdmin):
    list_display = ('id', 'member', 'amount', 'type', 'related_id', 'created_at')
    list_filter = ('type',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'price', 'points_price', 'stock', 'status', 'created_at')
    list_filter = ('status',)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'member', 'product', 'quantity', 'pay_type', 'amount', 'points_cost', 'created_at')
    list_filter = ('pay_type',)


@admin.register(PointsRecord)
class PointsRecordAdmin(admin.ModelAdmin):
    list_display = ('id', 'member', 'change', 'type', 'related_id', 'created_at')
    list_filter = ('type',)


@admin.register(Queue)
class QueueAdmin(admin.ModelAdmin):
    list_display = ('id', 'member', 'queue_no', 'status', 'joined_at', 'assigned_at')
    list_filter = ('status',)
