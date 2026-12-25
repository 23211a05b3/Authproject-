import os
from unittest.mock import patch
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

os.environ.update(APP_ENV='test', DATABASE_URL='postgresql://localhost/test')
with patch('psycopg_pool.ConnectionPool') as pool:
    pool.return_value.connection.side_effect = PoolTimeout('offline')
    import app
    with TestClient(app.app) as client:
        assert client.get('/health').status_code == 200
        assert client.get('/').url.path == '/login'
        assert client.get('/dashboard').url.path == '/login'
        assert client.get('/signup').status_code == 200
        pool.return_value.connection.assert_not_called()
        assert client.get('/ready').status_code == 503
        assert not app._schema_ready
        assert client.get('/login').status_code == 200
print('Offline startup PASS')
