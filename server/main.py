import os
import uvicorn
from .app import create_app, find_free_port


def main() -> None:
    host = '127.0.0.1'
    raw_port = os.environ.get('CSE_API_PORT', '0')
    try:
        parsed_port = int(raw_port)
    except ValueError:
        parsed_port = 0
    port = parsed_port if parsed_port > 0 else find_free_port(host)
    app = create_app()
    print(f'CSE Analyst Python API listening on http://{host}:{port}', flush=True)
    uvicorn.run(app, host=host, port=port, log_level='info')


if __name__ == '__main__':
    main()
