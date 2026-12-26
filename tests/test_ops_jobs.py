import time
from fastapi.testclient import TestClient
from server.app import create_app
import server.routes.macro_regime as mr_route
import server.routes.pipelines as pl_route
import server.routes.screener as sc_route
import server.routes.system as sys_route
from server.services.ops_jobs import get_ops_job, reset_ops_jobs_for_tests, start_ops_job


def test_ops_jobs_runner_non_blocking_duplicate_guard_and_completion():
    reset_ops_jobs_for_tests()
    release = False

    def _slow():
        t0 = time.monotonic()
        while not release and (time.monotonic() - t0) < 0.25:
            time.sleep(0.02)
        return {'success': True, 'message': 'Slow task finished cleanly.'}

    started1, snap1 = start_ops_job('test_slow', 'Slow Test', _slow)
    assert started1 is True
    assert snap1['running'] is True
    assert snap1['state'] == 'running'

    # Duplicate run of same job_key must be rejected cleanly without disturbing running job
    started2, snap2 = start_ops_job('test_slow', 'Slow Test', _slow)
    assert started2 is False
    assert snap2['running'] is True

    # Different job_key runs independently
    started_other, _ = start_ops_job('test_fast', 'Fast Test', lambda: {'message': 'Fast ok'})
    assert started_other is True

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        s1 = get_ops_job('test_slow')
        s2 = get_ops_job('test_fast')
        if s1 and not s1['running'] and s2 and not s2['running']:
            break
        time.sleep(0.03)

    final_slow = get_ops_job('test_slow')
    final_fast = get_ops_job('test_fast')
    assert final_slow is not None and final_slow['state'] == 'completed'
    assert final_fast is not None and final_fast['state'] == 'completed'
    assert final_slow['progress_pct'] == 100.0
    assert len(final_slow['logs']) >= 2


def test_converted_endpoints_return_202_immediately_and_keep_health_responsive(monkeypatch):
    reset_ops_jobs_for_tests()
    app = create_app()
    client = TestClient(app)

    def _mock_slow_recompute():
        time.sleep(0.12)
        return {'count': 10, 'failed': 0, 'calibration': type('C', (), {'model_dump': lambda self: {}})()}

    monkeypatch.setattr(sc_route, 'recompute_sector_benchmarks', lambda: None)
    monkeypatch.setattr(sc_route, 'recompute_all_scores', _mock_slow_recompute)
    monkeypatch.setattr(
        mr_route,
        'refresh_macro_regime_with_ai',
        lambda force=False: (time.sleep(0.12) or {'refreshed': True, 'message': 'Macro mocked ok'}),
    )
    monkeypatch.setattr(pl_route, 'compute_signals_from_db', lambda: (time.sleep(0.12) or 5))
    monkeypatch.setattr(sys_route, 'backup_database', lambda: 'data/backups/test.db')

    t0 = time.monotonic()
    r_rec = client.post('/api/screener/recompute-all?background=true')
    r_mac = client.post('/api/macro-regime/refresh?force=false&background=true')
    r_tech = client.post('/api/pipelines/compute-technical?background=true')
    r_bk = client.post('/api/system/backup?background=true')
    r_health = client.get('/api/health')
    elapsed = time.monotonic() - t0

    assert r_rec.status_code == 202
    assert r_mac.status_code == 202
    assert r_tech.status_code == 202
    assert r_bk.status_code == 202
    assert r_health.status_code == 200 and r_health.json()['status'] == 'ok'
    # Should return well before the combined 0.36s worker sleep
    assert elapsed < 0.35

    r_jobs = client.get('/api/ops/jobs')
    assert r_jobs.status_code == 200
    keys = {j['job_key'] for j in r_jobs.json()['jobs']}
    assert {'recompute_all', 'macro_refresh', 'compute_technical', 'backup_db'}.issubset(keys)

    # Wait cleanly for threads to complete
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        rj = client.get('/api/ops/jobs').json()
        if rj['active_count'] == 0:
            break
        time.sleep(0.03)

    final_jobs = {j['job_key']: j for j in client.get('/api/ops/jobs').json()['jobs']}
    assert final_jobs['recompute_all']['state'] == 'completed'
    assert final_jobs['macro_refresh']['state'] == 'completed'
    assert final_jobs['compute_technical']['state'] == 'completed'
    assert final_jobs['backup_db']['state'] == 'completed'
