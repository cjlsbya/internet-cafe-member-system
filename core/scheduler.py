"""APScheduler 定时任务：每分钟实时扣费。

在 apps.py 的 ready() 中调用 start_scheduler() 启动，仅在 runserver 主进程启动一次，
避免 autoreload 重复启动、以及 migrate/test 等命令误触发。
"""
from apscheduler.schedulers.background import BackgroundScheduler

_scheduler = None


def start_scheduler():
    global _scheduler
    if _scheduler is not None:
        return
    from .views import charge_ongoing_sessions  # 延迟导入，避免循环依赖

    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        charge_ongoing_sessions,
        'interval',
        minutes=1,
        id='charge_sessions',
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )
    _scheduler.start()


def stop_scheduler():
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
