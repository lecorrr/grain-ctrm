from importlib.metadata import version

from grain_ctrm.celery import app as celery_app

__version__ = version("grain-ctrm")

__all__ = ["__version__", "celery_app"]
