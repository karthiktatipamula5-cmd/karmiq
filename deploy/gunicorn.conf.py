"""Gunicorn production configuration for KARMIQ."""

import multiprocessing

bind = "unix:/run/karmiq/gunicorn.sock"
# For a small t3.micro/t2.micro (1 vCPU, 1 GB RAM), keep workers at 2 to avoid OOM.
workers = min(max(multiprocessing.cpu_count() * 2 + 1, 2), 3)
timeout = 60
graceful_timeout = 30
keepalive = 5
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"
loglevel = "info"
