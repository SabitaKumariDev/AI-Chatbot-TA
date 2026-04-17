"""
Celery application configuration for ClassroomRAG async ingestion pipeline.
"""
from celery import Celery
from pathlib import Path
from dotenv import load_dotenv
import os

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

celery_app = Celery(
    'classrag',
    broker=os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0'),
    backend=os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/1'),
    include=['tasks.ingestion'],
)

celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    # Reliability settings
    task_acks_late=True,           # Task only acked after completion/failure
    worker_prefetch_multiplier=1,  # Don't pre-fetch tasks (fair dispatch)
    task_reject_on_worker_lost=True,
    # Result expiry
    result_expires=86400,          # 24 hours
    # Single worker for ChromaDB write safety
    worker_max_tasks_per_child=100,
    # Connection resilience
    broker_connection_retry_on_startup=True,
    broker_connection_retry=True,
    broker_connection_max_retries=3,
)
