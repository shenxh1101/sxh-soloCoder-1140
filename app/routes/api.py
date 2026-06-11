import json
from flask import Blueprint, request, jsonify
from app import db
from app.models import Task, TaskExecution, EnvVariable
from app.scheduler_manager import scheduler_manager

api_bp = Blueprint('api', __name__)


def parse_json_task(data, task=None):
    if task is None:
        task = Task()
    task.name = data.get('name', task.name or '').strip()
    task.description = data.get('description', task.description or '')
    task.task_type = data.get('task_type', task.task_type or 'python_expression')
    task.content = data.get('content', task.content or '')
    task.trigger_type = data.get('trigger_type', task.trigger_type or 'cron')
    task.cron_expression = data.get('cron_expression', task.cron_expression)
    task.interval_seconds = data.get('interval_seconds', task.interval_seconds)
    task.is_paused = data.get('is_paused', task.is_paused)
    task.is_active = data.get('is_active', task.is_active if hasattr(task, 'is_active') else True)
    task.max_retries = data.get('max_retries', task.max_retries or 0)
    task.retry_delay = data.get('retry_delay', task.retry_delay or 60)
    if 'dependencies' in data:
        task.set_dependencies(data.get('dependencies', []))
    task.notify_on_success = data.get('notify_on_success', task.notify_on_success)
    task.notify_on_failure = data.get('notify_on_failure', task.notify_on_failure if hasattr(task, 'notify_on_failure') else True)
    task.notification_emails = data.get('notification_emails', task.notification_emails or '')
    return task


@api_bp.route('/tasks', methods=['GET'])
def api_list_tasks():
    tasks = Task.query.order_by(Task.created_at.desc()).all()
    return jsonify([t.to_dict() for t in tasks])


@api_bp.route('/tasks/<int:task_id>', methods=['GET'])
def api_get_task(task_id):
    task = Task.query.get_or_404(task_id)
    return jsonify(task.to_dict())


@api_bp.route('/tasks', methods=['POST'])
def api_create_task():
    data = request.get_json() or {}
    if not data.get('name'):
        return jsonify({'error': 'name is required'}), 400
    if not data.get('content'):
        return jsonify({'error': 'content is required'}), 400
    task = parse_json_task(data)
    db.session.add(task)
    db.session.commit()
    scheduler_manager.add_task(task)
    return jsonify(task.to_dict()), 201


@api_bp.route('/tasks/<int:task_id>', methods=['PUT'])
def api_update_task(task_id):
    task = Task.query.get_or_404(task_id)
    data = request.get_json() or {}
    task = parse_json_task(data, task)
    db.session.commit()
    scheduler_manager.update_task(task)
    return jsonify(task.to_dict())


@api_bp.route('/tasks/<int:task_id>', methods=['DELETE'])
def api_delete_task(task_id):
    task = Task.query.get_or_404(task_id)
    scheduler_manager.delete_task(task_id)
    db.session.delete(task)
    db.session.commit()
    return jsonify({'message': 'Task deleted'}), 204


@api_bp.route('/tasks/<int:task_id>/run', methods=['POST'])
def api_run_task(task_id):
    task = Task.query.get_or_404(task_id)
    scheduler_manager.run_task_now(task_id, triggered_by='api')
    return jsonify({'message': 'Task triggered'})


@api_bp.route('/tasks/<int:task_id>/pause', methods=['POST'])
def api_pause_task(task_id):
    task = Task.query.get_or_404(task_id)
    task.is_paused = True
    db.session.commit()
    scheduler_manager.pause_task(task_id)
    return jsonify({'message': 'Task paused'})


@api_bp.route('/tasks/<int:task_id>/resume', methods=['POST'])
def api_resume_task(task_id):
    task = Task.query.get_or_404(task_id)
    task.is_paused = False
    db.session.commit()
    scheduler_manager.resume_task(task_id)
    return jsonify({'message': 'Task resumed'})


@api_bp.route('/tasks/<int:task_id>/executions', methods=['GET'])
def api_task_executions(task_id):
    task = Task.query.get_or_404(task_id)
    limit = request.args.get('limit', 50, type=int)
    executions = TaskExecution.query.filter_by(task_id=task_id)\
        .order_by(TaskExecution.start_time.desc()).limit(limit).all()
    return jsonify([e.to_dict() for e in executions])


@api_bp.route('/executions', methods=['GET'])
def api_list_executions():
    task_id = request.args.get('task_id', type=int)
    limit = request.args.get('limit', 50, type=int)
    query = TaskExecution.query
    if task_id:
        query = query.filter_by(task_id=task_id)
    executions = query.order_by(TaskExecution.start_time.desc()).limit(limit).all()
    return jsonify([e.to_dict() for e in executions])


@api_bp.route('/executions/<int:exec_id>', methods=['GET'])
def api_get_execution(exec_id):
    execution = TaskExecution.query.get_or_404(exec_id)
    return jsonify(execution.to_dict())


@api_bp.route('/status', methods=['GET'])
def api_status():
    return jsonify(scheduler_manager.get_status())


@api_bp.route('/env', methods=['GET'])
def api_list_env():
    envs = EnvVariable.query.order_by(EnvVariable.key).all()
    return jsonify([e.to_dict() for e in envs])


@api_bp.route('/env', methods=['POST'])
def api_create_env():
    data = request.get_json() or {}
    key = data.get('key', '').strip()
    if not key:
        return jsonify({'error': 'key is required'}), 400
    existing = EnvVariable.query.filter_by(key=key).first()
    if existing:
        return jsonify({'error': 'key already exists'}), 409
    env = EnvVariable(
        key=key,
        value=data.get('value', ''),
        description=data.get('description', '')
    )
    db.session.add(env)
    db.session.commit()
    return jsonify(env.to_dict()), 201


@api_bp.route('/env/<int:env_id>', methods=['PUT'])
def api_update_env(env_id):
    env = EnvVariable.query.get_or_404(env_id)
    data = request.get_json() or {}
    env.value = data.get('value', env.value)
    env.description = data.get('description', env.description)
    db.session.commit()
    return jsonify(env.to_dict())


@api_bp.route('/env/<int:env_id>', methods=['DELETE'])
def api_delete_env(env_id):
    env = EnvVariable.query.get_or_404(env_id)
    db.session.delete(env)
    db.session.commit()
    return jsonify({'message': 'Environment variable deleted'}), 204
