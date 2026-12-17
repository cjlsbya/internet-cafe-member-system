"""角色权限：会员 / 管理员 会话隔离与访问拦截。

会话结构：
    request.session['role']     'member' 或 'admin'
    request.session['uid']      对应 Member.id 或 Admin.id
    request.session['username'] 登录名
"""
from functools import wraps

from django.shortcuts import redirect

from .models import Member, Admin


def current_member(request):
    """返回当前登录的会员对象，未登录或角色不符返回 None。"""
    uid = request.session.get('uid')
    if request.session.get('role') == 'member' and uid:
        try:
            return Member.objects.get(pk=uid)
        except Member.DoesNotExist:
            return None
    return None


def current_admin(request):
    """返回当前登录的管理员对象，未登录或角色不符返回 None。"""
    uid = request.session.get('uid')
    if request.session.get('role') == 'admin' and uid:
        try:
            return Admin.objects.get(pk=uid)
        except Admin.DoesNotExist:
            return None
    return None


def member_required(view):
    """仅会员可访问，否则跳转登录页。"""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if current_member(request) is None:
            return redirect('login')
        return view(request, *args, **kwargs)
    return wrapper


def admin_required(view):
    """仅管理员可访问，否则跳转登录页。"""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if current_admin(request) is None:
            return redirect('login')
        return view(request, *args, **kwargs)
    return wrapper
