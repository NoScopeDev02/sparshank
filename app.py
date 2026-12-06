import os
from backend import app

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    is_cloud = 'PORT' in os.environ
    app.run(
        host='0.0.0.0' if is_cloud else '127.0.0.1',
        port=port,
        debug=not is_cloud,
        use_reloader=False
    )
