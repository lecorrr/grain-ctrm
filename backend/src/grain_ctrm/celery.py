import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "grain_ctrm.settings")

app = Celery("grain_ctrm")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
