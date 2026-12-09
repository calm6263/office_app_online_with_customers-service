"""Gunicorn settings for the container (multiprocess Prometheus metrics, graceful restarts)."""
import os
import shutil

bind = "0.0.0.0:8000"
workers = int(os.environ.get("OFFICE_GUNICORN_WORKERS", "3"))
threads = int(os.environ.get("OFFICE_GUNICORN_THREADS", "2"))
timeout = 60
graceful_timeout = 30
max_requests = 2000
max_requests_jitter = 500
accesslog = "-"
# do not log query strings (may carry personal data)
access_log_format = '%(h)s "%(m)s %(U)s %(H)s" %(s)s %(b)s %(M)sms'

SECRET_PATHS = ("/reset-password/",)   # the rest of the path is a one-time token


def _masked_logger():
    from gunicorn.glogging import Logger

    class MaskingLogger(Logger):
        """Access log never stores one-time tokens that travel in the URL path."""

        def atoms(self, resp, req, environ, request_time):
            atoms = super().atoms(resp, req, environ, request_time)
            path = atoms.get("U", "")
            for prefix in SECRET_PATHS:
                if path.startswith(prefix):
                    atoms["U"] = prefix + "***"
            return atoms

    return MaskingLogger


logger_class = _masked_logger()


def on_starting(server):
    folder = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if folder:
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder, exist_ok=True)


def child_exit(server, worker):
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_flask_exporter.multiprocess import GunicornInternalPrometheusMetrics
        GunicornInternalPrometheusMetrics.mark_process_dead_on_child_exit(worker.pid)
