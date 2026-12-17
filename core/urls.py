from django.urls import path
from . import views

urlpatterns = [
    # 认证
    path('', views.login_view, name='index'),
    path('login/', views.login_view, name='login'),
    path('login/api/', views.login_api, name='login_api'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register_view, name='register'),

    # 会员端
    path('member/home/', views.member_home, name='member_home'),
    path('member/machines/', views.member_machines, name='member_machines'),
    path('member/machines/status/', views.machines_status, name='machines_status'),
    path('member/session/start/', views.session_start, name='session_start'),
    path('member/session/end/', views.session_end, name='session_end'),
    path('member/queue/join/', views.queue_join, name='queue_join'),
    path('member/queue/cancel/', views.queue_cancel, name='queue_cancel'),
    path('member/sessions/', views.my_sessions, name='my_sessions'),
    path('member/records/', views.member_records, name='member_records'),
    path('member/profile/', views.profile, name='profile'),
    path('member/mall/', views.member_mall, name='member_mall'),
    path('member/mall/buy/', views.member_buy, name='member_buy'),
    path('member/orders/', views.member_orders, name='member_orders'),

    # 管理员端（/manage/ 前缀，避开 Django 自带 /admin/）
    path('manage/home/', views.admin_home, name='admin_home'),
    path('manage/members/', views.admin_members, name='admin_members'),
    path('manage/machines/', views.admin_machines, name='admin_machines'),
    path('manage/sessions/', views.admin_sessions, name='admin_sessions'),
    path('manage/queue/', views.admin_queue, name='admin_queue'),
    path('manage/records/', views.admin_records, name='admin_records'),
    path('manage/products/', views.admin_products, name='admin_products'),
]
