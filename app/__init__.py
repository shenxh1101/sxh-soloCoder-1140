import os
import json
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, jsonify, Response, flash
from flask_sqlalchemy import SQLAlchemy
from config import Config

db = SQLAlchemy()

from app.models import Task, TaskExecution, EnvVariable
from app.scheduler_manager import scheduler_manager


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    db.init_app(app)

    with app.app_context():
        db.create_all()
        scheduler_manager.init_app(app)

    from app.routes.web import web_bp
    from app.routes.api import api_bp
    app.register_blueprint(web_bp)
    app.register_blueprint(api_bp, url_prefix='/api')

    return app
