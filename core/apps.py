import os
import sys

from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        # 只在 runserver 真正对外服务时启动定时任务：
        #  - 默认 autoreload 模式：子进程 RUN_MAIN=true
        #  - --noreload 模式：无 RUN_MAIN，但 argv 含 --noreload
        if 'runserver' not in sys.argv:
            return
        if os.environ.get('RUN_MAIN') == 'true' or '--noreload' in sys.argv:
            from .scheduler import start_scheduler
            start_scheduler()
