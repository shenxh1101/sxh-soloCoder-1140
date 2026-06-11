import json
from datetime import datetime
from app import db


class Task(db.Model):
    __tablename__ = 'tasks'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default='')
    task_type = db.Column(db.String(20), nullable=False)  # python_expression | command
    content = db.Column(db.Text, nullable=False)

    trigger_type = db.Column(db.String(20), nullable=False)  # cron | interval | date
    cron_expression = db.Column(db.String(100))  # minute hour day month day_of_week
    interval_seconds = db.Column(db.Integer)

    is_paused = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)

    max_retries = db.Column(db.Integer, default=0)
    retry_delay = db.Column(db.Integer, default=60)

    dependencies = db.Column(db.Text, default='[]')  # JSON list of task IDs

    notify_on_success = db.Column(db.Boolean, default=False)
    notify_on_failure = db.Column(db.Boolean, default=True)
    notification_emails = db.Column(db.String(500), default='')

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    executions = db.relationship('TaskExecution', backref='task', lazy='dynamic',
                                 cascade='all, delete-orphan', order_by='TaskExecution.start_time.desc()')

    def get_dependencies(self):
        try:
            return json.loads(self.dependencies) if self.dependencies else []
        except (json.JSONDecodeError, TypeError):
            return []

    def set_dependencies(self, deps):
        self.dependencies = json.dumps(deps)

    def get_notification_email_list(self):
        if not self.notification_emails:
            return []
        return [e.strip() for e in self.notification_emails.split(',') if e.strip()]

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'task_type': self.task_type,
            'content': self.content,
            'trigger_type': self.trigger_type,
            'cron_expression': self.cron_expression,
            'interval_seconds': self.interval_seconds,
            'is_paused': self.is_paused,
            'is_active': self.is_active,
            'max_retries': self.max_retries,
            'retry_delay': self.retry_delay,
            'dependencies': self.get_dependencies(),
            'notify_on_success': self.notify_on_success,
            'notify_on_failure': self.notify_on_failure,
            'notification_emails': self.notification_emails,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }

    def __repr__(self):
        return f'<Task {self.name}>'


class TaskExecution(db.Model):
    __tablename__ = 'task_executions'

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id'), nullable=False)
    start_time = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    end_time = db.Column(db.DateTime)
    status = db.Column(db.String(20), nullable=False)  # running | success | failed | skipped
    output = db.Column(db.Text, default='')
    error_message = db.Column(db.Text, default='')
    retry_count = db.Column(db.Integer, default=0)
    triggered_by = db.Column(db.String(50), default='scheduler')  # scheduler | manual | dependency

    def to_dict(self):
        return {
            'id': self.id,
            'task_id': self.task_id,
            'task_name': self.task.name if self.task else None,
            'start_time': self.start_time.isoformat() if self.start_time else None,
            'end_time': self.end_time.isoformat() if self.end_time else None,
            'status': self.status,
            'output': self.output,
            'error_message': self.error_message,
            'retry_count': self.retry_count,
            'triggered_by': self.triggered_by,
            'duration': (
                (self.end_time - self.start_time).total_seconds()
                if self.end_time and self.start_time else None
            )
        }

    def __repr__(self):
        return f'<TaskExecution task={self.task_id} status={self.status}>'


class EnvVariable(db.Model):
    __tablename__ = 'env_variables'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(200), nullable=False, unique=True)
    value = db.Column(db.Text, default='')
    description = db.Column(db.String(500), default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'key': self.key,
            'value': self.value,
            'description': self.description,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }

    def __repr__(self):
        return f'<EnvVariable {self.key}>'
