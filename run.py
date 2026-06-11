import os
import sys
import signal

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

from app import create_app
from app.scheduler_manager import scheduler_manager

app = create_app()


def signal_handler(sig, frame):
    print('\nShutting down scheduler...')
    scheduler_manager.shutdown()
    sys.exit(0)


if __name__ == '__main__':
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    host = os.environ.get('HOST', '0.0.0.0')
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('DEBUG', 'false').lower() in ['true', '1']

    print('[*] Task Scheduler Dashboard starting...')
    print(f'[*] Access URL: http://{host}:{port}')
    print(f'[*] Debug mode: {"enabled" if debug else "disabled"}')
    print('[*] API docs available at /status page')

    try:
        app.run(host=host, port=port, debug=debug, use_reloader=False)
    finally:
        scheduler_manager.shutdown()
