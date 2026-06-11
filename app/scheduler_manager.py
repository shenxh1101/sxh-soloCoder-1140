import os
import sys
import io
import time
import subprocess
import traceback
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR, JobEvent

from app import db
from app.models import Task, TaskExecution, EnvVariable
from app.notifier import send_notification


class SchedulerManager:
    def __init__(self):
        self.scheduler = None
        self.app = None

    def init_app(self, app):
        self.app = app
        self.scheduler = BackgroundScheduler(timezone='UTC')
        self.scheduler.add_listener(self._on_job_executed, EVENT_JOB_EXECUTED)
        self.scheduler.add_listener(self._on_job_error, EVENT_JOB_ERROR)
        self.scheduler.start()
        self._load_active_tasks()

    def _load_active_tasks(self):
        with self.app.app_context():
            tasks = Task.query.filter_by(is_active=True, is_paused=False).all()
            for task in tasks:
                self._add_task_to_scheduler(task)

    def _build_trigger(self, task):
        if task.trigger_type == 'cron':
            if not task.cron_expression:
                return None
            parts = task.cron_expression.strip().split()
            if len(parts) < 5:
                parts = parts + ['*'] * (5 - len(parts))
            return CronTrigger(
                minute=parts[0],
                hour=parts[1],
                day=parts[2],
                month=parts[3],
                day_of_week=parts[4]
            )
        elif task.trigger_type == 'interval':
            if not task.interval_seconds or task.interval_seconds <= 0:
                return None
            return IntervalTrigger(seconds=task.interval_seconds)
        return None

    def _add_task_to_scheduler(self, task):
        trigger = self._build_trigger(task)
        if not trigger:
            return
        job_id = f'task_{task.id}'
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
        self.scheduler.add_job(
            self._execute_task,
            trigger=trigger,
            id=job_id,
            args=[task.id, 'scheduler'],
            replace_existing=True
        )

    def _get_env_dict(self):
        with self.app.app_context():
            envs = EnvVariable.query.all()
        env = os.environ.copy()
        for e in envs:
            env[e.key] = e.value
        return env

    def _execute_task(self, task_id, triggered_by='scheduler'):
        with self.app.app_context():
            task = Task.query.get(task_id)
            if not task or not task.is_active:
                return
            execution = TaskExecution(
                task_id=task_id,
                status='running',
                triggered_by=triggered_by
            )
            db.session.add(execution)
            db.session.commit()
            execution_id = execution.id
            self._run_with_retry(task, execution_id, 0)

    def _run_with_retry(self, task, execution_id, retry_count):
        try:
            output, error_msg = self._run_task_content(task)
            with self.app.app_context():
                execution = TaskExecution.query.get(execution_id)
                execution.end_time = datetime.utcnow()
                execution.output = output
                execution.error_message = error_msg
                execution.retry_count = retry_count
                execution.status = 'failed' if error_msg else 'success'
                db.session.commit()

                if execution.status == 'failed' and retry_count < task.max_retries:
                    time.sleep(task.retry_delay)
                    self._run_with_retry(task, execution_id, retry_count + 1)
                    return

                if execution.status == 'success':
                    self._trigger_dependent_tasks(task)

                self._send_notifications(task, execution)

        except Exception as e:
            with self.app.app_context():
                execution = TaskExecution.query.get(execution_id)
                if execution:
                    execution.end_time = datetime.utcnow()
                    execution.status = 'failed'
                    execution.error_message = str(e) + '\n' + traceback.format_exc()
                    execution.retry_count = retry_count
                    db.session.commit()
                if retry_count < task.max_retries:
                    time.sleep(task.retry_delay)
                    self._run_with_retry(task, execution_id, retry_count + 1)
                    return

    def _run_task_content(self, task):
        output_buffer = io.StringIO()
        error_buffer = io.StringIO()
        env = self._get_env_dict()

        try:
            if task.task_type == 'python_expression':
                old_stdout = sys.stdout
                old_stderr = sys.stderr
                sys.stdout = output_buffer
                sys.stderr = error_buffer
                try:
                    exec(task.content, {'env': env})
                finally:
                    sys.stdout = old_stdout
                    sys.stderr = old_stderr
            elif task.task_type == 'command':
                result = subprocess.run(
                    task.content,
                    shell=True,
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=3600
                )
                output_buffer.write(result.stdout or '')
                if result.stderr:
                    error_buffer.write(result.stderr)
                if result.returncode != 0:
                    error_buffer.write(f'\nExit code: {result.returncode}')

            output = output_buffer.getvalue()
            error_msg = error_buffer.getvalue()
            return output[:10000], error_msg[:10000]

        except subprocess.TimeoutExpired as e:
            return output_buffer.getvalue()[:10000], f'Task timed out: {str(e)}'[:10000]
        except Exception as e:
            return output_buffer.getvalue()[:10000], f'{str(e)}\n{traceback.format_exc()}'[:10000]

    def _trigger_dependent_tasks(self, task):
        dep_ids = task.get_dependencies()
        if not dep_ids:
            return
        all_tasks = {t.id: t for t in Task.query.all()}
        for t in all_tasks.values():
            if task.id in t.get_dependencies():
                if t.is_active and not t.is_paused:
                    self.run_task_now(t.id, triggered_by='dependency')

    def _send_notifications(self, task, execution):
        if execution.status == 'success' and not task.notify_on_success:
            return
        if execution.status == 'failed' and not task.notify_on_failure:
            return
        emails = task.get_notification_email_list()
        if not emails:
            return
        subject = f'[Task {execution.status}] {task.name}'
        body = f'''
Task: {task.name}
Status: {execution.status}
Start Time: {execution.start_time}
End Time: {execution.end_time}
Retry Count: {execution.retry_count}
Triggered By: {execution.triggered_by}

Error Message:
{execution.error_message}

Output:
{execution.output}
'''
        with self.app.app_context():
            send_notification(emails, subject, body)

    def _on_job_executed(self, event):
        pass

    def _on_job_error(self, event):
        pass

    def add_task(self, task):
        if task.is_active and not task.is_paused:
            self._add_task_to_scheduler(task)

    def update_task(self, task):
        job_id = f'task_{task.id}'
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
        if task.is_active and not task.is_paused:
            self._add_task_to_scheduler(task)

    def delete_task(self, task_id):
        job_id = f'task_{task_id}'
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)

    def pause_task(self, task_id):
        job_id = f'task_{task_id}'
        if self.scheduler.get_job(job_id):
            self.scheduler.pause_job(job_id)

    def resume_task(self, task_id):
        job_id = f'task_{task_id}'
        if self.scheduler.get_job(job_id):
            self.scheduler.resume_job(job_id)

    def run_task_now(self, task_id, triggered_by='manual'):
        self._execute_task(task_id, triggered_by=triggered_by)

    def get_status(self):
        jobs = self.scheduler.get_jobs() if self.scheduler else []
        with self.app.app_context():
            total_tasks = Task.query.count()
            active_tasks = Task.query.filter_by(is_active=True).count()
            paused_tasks = Task.query.filter_by(is_paused=True).count()
        return {
            'scheduler_running': self.scheduler.running if self.scheduler else False,
            'scheduled_jobs': len(jobs),
            'total_tasks': total_tasks,
            'active_tasks': active_tasks,
            'paused_tasks': paused_tasks,
            'jobs': [
                {
                    'id': job.id,
                    'name': job.name,
                    'next_run_time': job.next_run_time.isoformat() if job.next_run_time else None
                }
                for job in jobs
            ]
        }

    def shutdown(self):
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown()


scheduler_manager = SchedulerManager()
