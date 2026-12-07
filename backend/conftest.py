"""Pytest bootstrap for the backend tree.

Mirrors the demo container layout: tests run from ``backend/`` and import
``core``/``domain`` as top-level packages. Environment defaults only apply
when the harness has not supplied them (docker compose sets the real
DATABASE_URL/REDIS_URL/PROJECT_ID/JWT_SECRET).
"""
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DATABASE_URL", "postgresql://wangxu:test-only@127.0.0.1:18152/wangxu")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("PROJECT_ID", "wangxu-0073-test")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-at-least-32-characters-long-0123456789")
