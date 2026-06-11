import json
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, Response, current_app
from app import db
from app.models import Task, TaskExecution, EnvVariable
from app.scheduler_manager import scheduler_manager

web_bp = Blueprint('web', __name__)


def parse_form_task(form, task=None):
    if task is None:
        task = Task()
    task.name = form.get('name', '').strip()
    task.description = form.get('description', '').strip()
    task.task_type = form.get('task_type', 'python_expression')
    task.content = form.get('content', '')
    task.trigger_type = form.get('trigger_type', 'cron')
    task.cron_expression = form.get('cron_expression', '').strip() or None
    interval = form.get('interval_seconds', '').strip()
    task.interval_seconds = int(interval) if interval else None
    task.is_paused = form.get('is_paused') == 'on'
    task.is_active = form.get('is_active', 'on') == 'on'
    max_retries = form.get('max_retries', '0').strip()
    task.max_retries = int(max_retries) if max_retries else 0
    retry_delay = form.get('retry_delay', '60').strip()
    task.retry_delay = int(retry_delay) if retry_delay else 60
    deps_raw = form.get('dependencies', '')
    deps = []
    if deps_raw:
        try:
            deps = [int(x.strip()) for x in deps_raw.split(',') if x.strip().isdigit()]
        except (ValueError, TypeError):
            deps = []
    task.set_dependencies(deps)
    task.notify_on_success = form.get('notify_on_success') == 'on'
    task.notify_on_failure = form.get('notify_on_failure', 'on') == 'on'
    task.notification_emails = form.get('notification_emails', '').strip()
    return task


@web_bp.route('/')
def index():
    status = scheduler_manager.get_status()
    tasks = Task.query.order_by(Task.created_at.desc()).all()
    return render_template('index.html', tasks=tasks, status=status)


@web_bp.route('/task/new', methods=['GET', 'POST'])
def task_new():
    if request.method == 'POST':
        task = parse_form_task(request.form)
        db.session.add(task)
        db.session.commit()
        scheduler_manager.add_task(task)
        flash('Task created successfully', 'success')
        return redirect(url_for('web.index'))
    all_tasks = Task.query.all()
    return render_template('task_form.html', task=None, all_tasks=all_tasks)


@web_bp.route('/task/<int:task_id>/edit', methods=['GET', 'POST'])
def task_edit(task_id):
    task = Task.query.get_or_404(task_id)
    if request.method == 'POST':
        task = parse_form_task(request.form, task)
        db.session.commit()
        scheduler_manager.update_task(task)
        flash('Task updated successfully', 'success')
        return redirect(url_for('web.index'))
    all_tasks = Task.query.filter(Task.id != task_id).all()
    return render_template('task_form.html', task=task, all_tasks=all_tasks)


@web_bp.route('/task/<int:task_id>/delete', methods=['POST'])
def task_delete(task_id):
    task = Task.query.get_or_404(task_id)
    scheduler_manager.delete_task(task_id)
    db.session.delete(task)
    db.session.commit()
    flash('Task deleted successfully', 'success')
    return redirect(url_for('web.index'))


@web_bp.route('/task/<int:task_id>/run', methods=['POST'])
def task_run(task_id):
    task = Task.query.get_or_404(task_id)
    scheduler_manager.run_task_now(task_id, triggered_by='manual')
    flash('Task triggered successfully', 'success')
    return redirect(url_for('web.index'))


@web_bp.route('/task/<int:task_id>/pause', methods=['POST'])
def task_pause(task_id):
    task = Task.query.get_or_404(task_id)
    task.is_paused = True
    db.session.commit()
    scheduler_manager.pause_task(task_id)
    flash('Task paused', 'success')
    return redirect(url_for('web.index'))


@web_bp.route('/task/<int:task_id>/resume', methods=['POST'])
def task_resume(task_id):
    task = Task.query.get_or_404(task_id)
    task.is_paused = False
    db.session.commit()
    scheduler_manager.resume_task(task_id)
    flash('Task resumed', 'success')
    return redirect(url_for('web.index'))


@web_bp.route('/executions')
def executions():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 50, type=int)
    task_id = request.args.get('task_id', type=int)
    query = TaskExecution.query
    if task_id:
        query = query.filter_by(task_id=task_id)
    pagination = query.order_by(TaskExecution.start_time.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    tasks = Task.query.all()
    return render_template('executions.html', executions=pagination.items,
                           pagination=pagination, tasks=tasks, current_task_id=task_id)


@web_bp.route('/executions/<int:exec_id>')
def execution_detail(exec_id):
    execution = TaskExecution.query.get_or_404(exec_id)
    return render_template('execution_detail.html', execution=execution)


@web_bp.route('/env')
def env_list():
    envs = EnvVariable.query.order_by(EnvVariable.key).all()
    return render_template('env.html', envs=envs)


@web_bp.route('/env/new', methods=['POST'])
def env_new():
    key = request.form.get('key', '').strip()
    if key:
        existing = EnvVariable.query.filter_by(key=key).first()
        if existing:
            flash('Environment variable already exists', 'error')
        else:
            env = EnvVariable(
                key=key,
                value=request.form.get('value', ''),
                description=request.form.get('description', '').strip()
            )
            db.session.add(env)
            db.session.commit()
            flash('Environment variable created', 'success')
    return redirect(url_for('web.env_list'))


@web_bp.route('/env/<int:env_id>/edit', methods=['POST'])
def env_edit(env_id):
    env = EnvVariable.query.get_or_404(env_id)
    env.value = request.form.get('value', '')
    env.description = request.form.get('description', '').strip()
    db.session.commit()
    flash('Environment variable updated', 'success')
    return redirect(url_for('web.env_list'))


@web_bp.route('/env/<int:env_id>/delete', methods=['POST'])
def env_delete(env_id):
    env = EnvVariable.query.get_or_404(env_id)
    db.session.delete(env)
    db.session.commit()
    flash('Environment variable deleted', 'success')
    return redirect(url_for('web.env_list'))


@web_bp.route('/backup')
def backup():
    tasks = [t.to_dict() for t in Task.query.all()]
    envs = [e.to_dict() for e in EnvVariable.query.all()]
    data = {
        'version': 1,
        'exported_at': datetime.utcnow().isoformat(),
        'tasks': tasks,
        'env_variables': envs
    }
    json_data = json.dumps(data, indent=2, ensure_ascii=False)
    return Response(
        json_data,
        mimetype='application/json',
        headers={'Content-Disposition': 'attachment; filename=scheduler_backup.json'}
    )


@web_bp.route('/restore', methods=['GET', 'POST'])
def restore():
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file uploaded', 'error')
            return redirect(url_for('web.restore'))
        file = request.files['file']
        if file.filename == '':
            flash('No file selected', 'error')
            return redirect(url_for('web.restore'))
        try:
            data = json.load(file)
            if 'tasks' in data:
                mode = request.form.get('mode', 'replace')
                if mode == 'replace':
                    TaskExecution.query.delete()
                    Task.query.delete()
                    EnvVariable.query.delete()
                for t_data in data.get('tasks', []):
                    t_data.pop('id', None)
                    t_data.pop('created_at', None)
                    t_data.pop('updated_at', None)
                    deps = t_data.pop('dependencies', [])
                    task = Task(**t_data)
                    task.set_dependencies(deps)
                    db.session.add(task)
                for e_data in data.get('env_variables', []):
                    e_data.pop('id', None)
                    e_data.pop('created_at', None)
                    e_data.pop('updated_at', None)
                    existing = EnvVariable.query.filter_by(key=e_data.get('key')).first()
                    if existing:
                        existing.value = e_data.get('value', '')
                        existing.description = e_data.get('description', '')
                    else:
                        env = EnvVariable(**e_data)
                        db.session.add(env)
                db.session.commit()
                scheduler_manager.shutdown()
                scheduler_manager.init_app(current_app)
                flash('Configuration restored successfully', 'success')
                return redirect(url_for('web.index'))
        except Exception as e:
            flash(f'Failed to restore: {str(e)}', 'error')
            return redirect(url_for('web.restore'))
    return render_template('restore.html')


@web_bp.route('/status')
def status():
    status_data = scheduler_manager.get_status()
    return render_template('status.html', status=status_data)
