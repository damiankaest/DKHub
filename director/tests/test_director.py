import json
import os
import socket
import subprocess
import time
from urllib.request import urlopen

import pytest
from fastapi.testclient import TestClient

from director import main, service_data

client = TestClient(main.app)
TOKEN = {'X-Director-Token': 'test-token'}


def test_auth_search_and_input_validation(monkeypatch):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    calls = []
    def fake(*args, **kwargs):
        calls.append(args)
        return json.dumps({'Name':'nginx', 'Description':'server', 'StarCount':'10', 'IsOfficial':'[OK]'})
    monkeypatch.setattr(main, 'docker', fake)
    assert client.get('/search?q=nginx').status_code == 403
    assert client.get('/search?q=--bad', headers=TOKEN).status_code == 422
    response = client.get('/search?q=nginx', headers=TOKEN)
    assert response.json()[0]['name'] == 'nginx'
    assert calls == [('search', '--limit', '10', '--format', '{{json .}}', 'nginx')]
    assert client.post('/services', headers=TOKEN, json={'name':'bad', 'image':'--privileged:yes', 'port':80}).status_code == 422
    assert client.post('/services/not-ours/stop', headers=TOKEN).status_code == 404


@pytest.mark.parametrize("volumes", [
    [{"key": "state", "target": "/state,readonly"}],
    [{"key": "state", "target": "/state"}, {"key": "logs", "target": "/state/logs"}],
    [{"key": "state", "target": "/state"}, {"key": "state", "target": "/logs"}],
])
def test_invalid_volume_mounts_fail_before_docker(monkeypatch, volumes):
    monkeypatch.setenv("DKDIRECTOR_TOKEN", "test-token")
    monkeypatch.setattr(main, "docker", lambda *args: pytest.fail("Docker must not run"))
    response = client.post("/services", headers=TOKEN, json={
        "name": "Test", "image": "nginx:latest", "volumes": volumes,
    })
    assert response.status_code == 422


def test_only_inspected_managed_services_can_be_stopped(monkeypatch):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    service_id = 'dkhub-' + 'a' * 32
    calls = []
    def fake(*args, **kwargs):
        calls.append(args)
        return json.dumps([{'Name':'/' + service_id, 'Config':{'Labels':{}, 'Image':'nginx:latest'}, 'State':{}, 'NetworkSettings':{}}])
    monkeypatch.setattr(main, 'docker', fake)
    assert client.post(f'/services/{service_id}/stop', headers=TOKEN).status_code == 404
    assert all(args[0] != 'stop' for args in calls)


def test_install_publishes_a_fixed_port_not_reserved_by_other_services(monkeypatch):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    # The first candidate belongs to a stopped service, the second one is free.
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        free = sock.getsockname()[1]
    monkeypatch.setattr(main.random, 'sample', lambda *args: [20000, free])
    calls = []
    def fake(*args, **kwargs):
        calls.append(args)
        if args[0] == 'ps':
            return 'abc123\n'
        if args == ('inspect', '--', 'abc123'):
            return json.dumps([{'HostConfig': {'PortBindings': {'80/tcp': [{'HostPort': '20000'}]}}}])
        if args[:2] == ('image', 'inspect'):
            return '{"80/tcp":{}}'
        if args[0] == 'inspect':
            return json.dumps([{'Name': '/' + args[-1], 'Config': {'Labels': {'io.dkhub.director': 'managed'}}}])
        return ''
    monkeypatch.setattr(main, 'docker', fake)
    response = client.post('/services', headers=TOKEN, json={'name':'Test', 'image':'nginx:latest', 'port':80})
    assert response.status_code == 201, response.text
    run = next(args for args in calls if args[0] == 'run')
    assert run[run.index('--publish') + 1] == f'127.0.0.1:{free}:80'


def fake_docker(calls, declared='{"8080/tcp":{}}', run_errors=(), loaded=True):
    errors = list(run_errors)
    local = {'image': loaded}
    def fake(*args, **kwargs):
        calls.append(args)
        if args[:2] == ('image', 'inspect'):
            if not local['image']:
                raise main.HTTPException(502, 'missing')
            return declared
        if args[0] == 'pull':
            local['image'] = True
        if args[0] == 'run' and errors:
            error = main.HTTPException(502, 'failed')
            error.stderr = errors.pop(0)
            raise error
        if args[:2] == ('inspect', '--format'):
            return 'created\n'
        if args[0] == 'inspect':
            return json.dumps([{'Name': '/' + args[-1], 'Config': {'Labels': {'io.dkhub.director': 'managed'}}}])
        return ''
    return fake


def install(monkeypatch, calls, port=None, **options):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    monkeypatch.setattr(main, 'docker', fake_docker(calls, **options))
    body = {'name': 'Test', 'image': 'nginx:latest'}
    if port:
        body['port'] = port
    return client.post('/services', headers=TOKEN, json=body)


def published(calls):
    return [args[args.index('--publish') + 1] for args in calls if args[0] == 'run']


def test_single_declared_port_is_used_after_loading_the_image(monkeypatch):
    calls = []
    assert install(monkeypatch, calls, loaded=False, declared='{"53/udp":{},"8080/tcp":{}}').status_code == 201
    assert [args[0] for args in calls][:3] == ['image', 'pull', 'image']
    assert published(calls)[0].endswith(':8080')
    run = next(args for args in calls if args[0] == 'run')
    assert run[run.index('--restart') + 1] == 'unless-stopped'


@pytest.mark.parametrize('declared,ports', [('null', []), ('{"53/udp":{}}', []), ('{"443/tcp":{},"80/tcp":{}}', [80, 443])])
def test_missing_or_ambiguous_ports_ask_instead_of_creating_a_container(monkeypatch, declared, ports):
    calls = []
    response = install(monkeypatch, calls, declared=declared)
    assert response.status_code == 200
    assert response.json() == {'port_required': True, 'ports': ports}
    assert not any(args[0] == 'run' for args in calls)


def test_manual_port_wins_and_a_port_conflict_retries_with_another_port(monkeypatch):
    calls = []
    response = install(monkeypatch, calls, port=3000, run_errors=['Bind failed: port is already allocated'])
    assert response.status_code == 201
    first, second = published(calls)
    assert first != second and second.endswith(':3000')
    assert [args[0] for args in calls].count('rm') == 1


def test_other_start_errors_are_not_retried_and_leave_no_container(monkeypatch):
    calls = []
    response = install(monkeypatch, calls, run_errors=['exec: not found'])
    assert response.status_code == 502 and 'Einstellungen' in response.json()['detail']
    assert len(published(calls)) == 1
    assert [args[0] for args in calls].count('rm') == 1


def test_silently_unpublished_port_is_replaced(monkeypatch):
    calls = []
    states = iter([True, True, False, False])
    monkeypatch.setattr(main.time, 'sleep', lambda _: None)
    monkeypatch.setattr(main, 'inspect_service', lambda _: {'port_blocked': next(states)})
    assert install(monkeypatch, calls).status_code == 201
    first, second = published(calls)
    assert first != second
    assert [args[:2] for args in calls].count(('rm', '-f')) == 1


def test_running_service_without_published_port_has_no_address():
    item = {'Name': '/dkhub-' + 'a' * 32, 'Config': {'Labels': {'io.dkhub.director': 'managed', 'io.dkhub.port': '80'}},
            'State': {'Status': 'running'}, 'NetworkSettings': {'Ports': {'80/tcp': []}},
            'HostConfig': {'PortBindings': {'80/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '25000'}]}}}
    view = main.service_view(item)
    assert view['port_blocked'] and view['host_port'] is None
    item['RestartCount'] = 3
    assert not main.service_view(item)['port_blocked']


def test_labels_keep_the_port_of_a_stopped_service_reserved(monkeypatch):
    # What Docker Desktop reports for a stopped container: no host port in its configuration.
    item = {'Name': '/dkhub-' + 'a' * 32, 'State': {'Status': 'exited'}, 'NetworkSettings': {'Ports': {}},
            'Config': {'Labels': {'io.dkhub.director': 'managed', 'io.dkhub.port': '80',
                                  'io.dkhub.host-ip': '192.168.1.5', 'io.dkhub.host-port': '25000'}},
            'HostConfig': {'PortBindings': {'80/tcp': [{'HostIp': '127.0.0.1', 'HostPort': ''}]}}}
    view = main.service_view(item)
    assert (view['fixed_port'], view['host_ip'], view['host_port']) == (True, '192.168.1.5', 25000)
    monkeypatch.setattr(main, 'docker', lambda *args, **kwargs: 'abc' if args[0] == 'ps' else json.dumps([item]))
    assert main.reserved_ports() == {25000}


def test_port_used_on_all_addresses_is_not_free():
    with socket.socket() as sock:
        sock.bind(('0.0.0.0', 0))
        sock.listen()
        assert not main.port_is_free('127.0.0.1', sock.getsockname()[1])


def test_stopped_service_reports_its_fixed_port_and_running_one_the_actual_port():
    item = {'Name': '/dkhub-' + 'a' * 32, 'Config': {'Labels': {'io.dkhub.director': 'managed', 'io.dkhub.port': '80'}},
            'State': {'Status': 'exited'}, 'NetworkSettings': {'Ports': {}},
            'HostConfig': {'PortBindings': {'80/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '25000'}]}}}
    assert main.service_view(item)['host_port'] == 25000
    item['HostConfig']['PortBindings']['80/tcp'][0]['HostPort'] = ''
    assert main.service_view(item)['host_port'] is None and not main.service_view(item)['fixed_port']
    item['NetworkSettings']['Ports'] = {'80/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '50123'}]}
    assert main.service_view(item)['host_port'] == 50123


@pytest.mark.parametrize('state,code,expected', [('running', 404, 'reachable'), ('running', None, 'unreachable'),
                                                 ('restarting', None, 'restarting'), ('exited', None, 'stopped')])
def test_health_states(monkeypatch, state, code, expected):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setattr(main, 'inspect_service', lambda _: {'state': state, 'host_ip': '127.0.0.1', 'host_port': 25000})
    monkeypatch.setattr(main, 'probe', lambda *args: code)
    assert client.get('/services/dkhub-x/health', headers=TOKEN).json()['status'] == expected


def test_missing_volume_is_reported_and_start_is_blocked(tmp_path, monkeypatch):
    from director import service_data
    from director.volumes import Volume

    service_id = 'dkhub-' + 'a' * 32
    volume = Volume(service_id, 'data', '/data')
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_DATA_DIR', str(tmp_path))
    service_data.save_definition(service_id, 'Test', 'nginx:latest', 80, '127.0.0.1', 25000, [volume])
    monkeypatch.setattr(main, 'inspect_service', lambda _: {
        'id': service_id, 'state': 'exited', 'volumes': [service_data.volume_view(volume)],
    })

    class MissingVolumeEngine:
        def names(self):
            return set()

    def docker(*args, **kwargs):
        assert args[0] == 'ps', 'Start must not run with a missing volume'
        return service_id

    monkeypatch.setattr(main, 'docker', docker)
    monkeypatch.setattr(service_data, 'volume_engine', MissingVolumeEngine)
    services = client.get('/services', headers=TOKEN).json()
    assert volume.name in services[0]['volume_issue']
    result = client.post(f'/services/{service_id}/start', headers=TOKEN)
    assert result.status_code == 409
    assert result.json()['detail'] == services[0]['volume_issue']


@pytest.mark.skipif(os.environ.get('DKDIRECTOR_DOCKER_TEST') != '1', reason='disposable Docker runner required')
def test_real_docker_web_service(monkeypatch):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    service_id = None
    try:
        response = client.post('/services', headers=TOKEN, json={'name':'Test', 'image':'traefik/whoami:v1.10.4', 'port':80})
        assert response.status_code == 201, response.text
        service = response.json()
        service_id = service['id']
        assert service['state'] == 'running' and service['host_ip'] == '127.0.0.1'
        for _ in range(30):
            try:
                with urlopen(f"http://127.0.0.1:{service['host_port']}/", timeout=2) as result:
                    assert result.status == 200
                    break
            except OSError:
                time.sleep(1)
        else:
            pytest.fail('Service did not become reachable')
        stopped = client.post(f'/services/{service_id}/stop', headers=TOKEN).json()
        assert stopped['state'] == 'exited' and stopped['host_port'] == service['host_port']
        assert service['host_port'] in main.reserved_ports()
        restarted = client.post(f'/services/{service_id}/start', headers=TOKEN).json()
        assert restarted['state'] == 'running' and restarted['host_port'] == service['host_port']
    finally:
        if service_id:
            subprocess.run(['docker', 'rm', '-f', service_id], check=True, capture_output=True)


@pytest.mark.skipif(os.environ.get('DKDIRECTOR_DOCKER_TEST') != '1', reason='disposable Docker runner required')
def test_hub_to_director_real_service(tmp_path, monkeypatch):
    import importlib.util
    import socket
    import sys
    from pathlib import Path
    from uuid import uuid4

    from director.volumes import DockerVolumes, SERVICE

    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'admin-test')
    monkeypatch.setenv('DKHUB_NO_AUTH', '0')
    state_dir = tmp_path / 'director'
    monkeypatch.setenv('DKDIRECTOR_DATA_DIR', str(state_dir))
    helper = os.environ.get('DKHUB_TEST_DOCKER_IMAGE', 'alpine:3.22')
    monkeypatch.setenv('DKDIRECTOR_BACKUP_IMAGE', helper)
    engine = DockerVolumes(helper)
    test_name = 'BackupTest-' + uuid4().hex
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    monkeypatch.setenv('DKDIRECTOR_PORT', str(port))
    process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'director.main:app', '--host', '127.0.0.1', '--port', str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    service_id = None
    try:
        for _ in range(50):
            try:
                with urlopen(f'http://127.0.0.1:{port}/not-found', timeout=1):
                    pass
            except Exception as exc:
                if getattr(exc, 'code', None) == 404:
                    break
                time.sleep(0.1)
        else:
            pytest.fail('Director did not start')
        backend_path = Path(__file__).resolve().parents[2] / 'backend' / 'main.py'
        monkeypatch.syspath_prepend(str(backend_path.parent))
        spec = importlib.util.spec_from_file_location('director_test_hub', backend_path)
        hub_module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = hub_module
        spec.loader.exec_module(hub_module)
        monkeypatch.setattr(hub_module, 'CATALOG', tmp_path / 'apps.json')
        hub = TestClient(hub_module.app)
        headers = {'Origin':'http://testserver', 'X-DKHub-Admin':'admin-test'}
        response = hub.post('/api/director/install', headers=headers, json={
            'name': test_name, 'image': 'traefik/whoami:v1.10.4',
            'volumes': [{'key': 'data', 'target': '/srv/data'}, {'key': 'logs', 'target': '/srv/logs'}],
        })
        assert response.status_code == 201, response.text
        service = response.json()
        service_id = service['id']
        assert hub.get('/api/apps').json()[-1]['url'] == f"http://127.0.0.1:{service['host_port']}"
        assert service['container_port'] == 80 and service['fixed_port']
        saved = json.loads((state_dir / 'services' / f'{service_id}.json').read_text())
        assert saved['host_port'] == service['host_port']
        assert saved['host_ip'] == service['host_ip'] == '127.0.0.1'
        assert saved['container_port'] == 80 and saved['image'] == 'traefik/whoami:v1.10.4'
        assert saved['name'] == test_name and service['autostart']
        assert saved['restart_policy'] == 'unless-stopped'
        assert engine.run('inspect', '--format', '{{.HostConfig.RestartPolicy.Name}}', service_id).strip() == 'unless-stopped'
        originals = engine.discover(service_id)
        assert len(originals) == 2
        base = f'/api/director/services/{service_id}'
        assert hub.post(base + '/backups', headers=headers).status_code == 409
        for volume in originals:
            payload = tmp_path / f'{volume.key}.txt'
            payload.write_text(volume.key, encoding='ascii')
            subprocess.run(['docker', 'cp', str(payload), f'{service_id}:{volume.target}/marker'],
                           check=True, capture_output=True)
        stopped = hub.post(base + '/stop', headers=headers).json()
        assert stopped['state'] == 'exited' and stopped['host_port'] == service['host_port']
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', service['host_port']))
            listener.listen()
            conflict = hub.post(base + '/start', headers=headers)
            assert conflict.status_code == 409 and 'belegt' in conflict.json()['detail']
        restarted = hub.post(base + '/start', headers=headers)
        assert restarted.status_code == 200, restarted.text
        assert restarted.json()['volumes'] == service['volumes']
        assert restarted.json()['host_port'] == service['host_port']
        assert hub.post(base + '/backups/list', headers=headers).json() == []
        for volume in originals:
            engine.helper(volume, 'sh', '-ec', 'test "$(cat /data/marker)" = "$1"',
                          'sh', volume.key, readonly=True)
        assert hub.post(base + '/stop', headers=headers).json()['state'] == 'exited'
        created = hub.post(base + '/backups', headers=headers)
        assert created.status_code == 201, created.text
        backup = created.json()
        assert hub.post(base + '/backups/list', headers=headers).json() == [backup]
        manifest = json.loads((state_dir / 'backups' / service_id / backup['id'] / 'manifest.json').read_text())
        assert manifest['service_definition'] == saved
        restore = base + f"/backups/{backup['id']}/restore"
        preview = hub.post(restore + '/preview', headers=headers)
        assert preview.status_code == 200, preview.text
        plan = preview.json()
        assert set(v['source'] for v in plan['targets']) == {v.name for v in originals}
        assert hub.post(restore, headers=headers, json={
            'plan_id': plan['plan_id'], 'confirmation': 'NO',
        }).status_code == 422
        assert engine.discover(service_id) == originals
        request = {'plan_id': plan['plan_id'], 'confirmation': 'RESTORE'}
        restored = hub.post(restore, headers=headers, json=request)
        assert restored.status_code == 200, restored.text
        assert {v['name'] for v in restored.json()['volumes']} == {v['name'] for v in plan['targets']}
        assert hub.post(restore, headers=headers, json=request).status_code == 409
        all_volumes = engine.discover(service_id)
        assert len(all_volumes) == 4
        for volume in all_volumes:
            engine.helper(volume, 'sh', '-ec', 'test "$(cat /data/marker)" = "$1"',
                          'sh', volume.key, readonly=True)
        # Change only the original to prove that start neither rolls back its data nor attaches the copy.
        engine.helper(originals[0], 'sh', '-ec', 'printf updated > /data/marker')
        restarted = hub.post(base + '/start', headers=headers).json()
        assert restarted['state'] == 'running' and restarted['host_port'] == service['host_port']
        assert restarted['volumes'] == service['volumes']
        engine.helper(originals[0], 'sh', '-ec', 'test "$(cat /data/marker)" = updated', readonly=True)
        assert engine.discover(service_id) == all_volumes
        # Activation puts the backed-up content into the service's own volumes and keeps the current data as a backup.
        generation = restored.json()['generation']
        assert hub.post(base + '/stop', headers=headers).json()['state'] == 'exited'
        restores = hub.post(base + '/backups/restores/list', headers=headers).json()
        assert [entry['generation'] for entry in restores] == [generation]
        activated = hub.post(base + f'/backups/restores/{generation}/activate', headers=headers)
        assert activated.status_code == 200, activated.text
        for volume in originals:
            engine.helper(volume, 'sh', '-ec', 'test "$(cat /data/marker)" = "$1"', 'sh', volume.key, readonly=True)
        assert engine.discover(service_id) == originals
        assert len(hub.post(base + '/backups/list', headers=headers).json()) == 2
        restarted = hub.post(base + '/start', headers=headers).json()
        assert restarted['state'] == 'running' and restarted['volumes'] == service['volumes']
    finally:
        process.terminate()
        process.wait(timeout=10)
        test_services = set(engine.run('ps', '-a', '--filter', f'label=io.dkhub.name={test_name}',
                                       '--format', '{{.Names}}').splitlines())
        if service_id:
            test_services.add(service_id)
        definitions = state_dir / 'services'
        for test_id in test_services | {path.stem for path in definitions.glob('*.json')}:
            if not SERVICE.fullmatch(test_id):
                continue
            if test_id in test_services:
                engine.run('rm', '-f', '--', test_id)
            for volume in engine.discover(test_id):
                engine.run('volume', 'rm', '--', volume.name)


def test_settings_reach_docker_through_a_temporary_file_only(monkeypatch):
    calls, seen = [], {}
    base = fake_docker(calls)
    def fake(*args, **kwargs):
        if args[0] == 'run':
            path = args[args.index('--env-file') + 1]
            seen['path'], seen['content'] = path, open(path, encoding='utf-8').read()
        return base(*args, **kwargs)
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    monkeypatch.setattr(main, 'docker', fake)
    body = {'name': 'Test', 'image': 'nginx:latest', 'env': [{'key': 'JWT_SECRET', 'value': 'sehr geheim = ä'}]}
    assert client.post('/services', headers=TOKEN, json=body).status_code == 201
    assert seen['content'] == 'JWT_SECRET=sehr geheim = ä\n'
    assert not os.path.exists(seen['path'])
    assert not any('geheim' in part for args in calls for part in args)


@pytest.mark.parametrize('env', [[{'key': 'A B', 'value': '1'}], [{'key': 'A', 'value': 'x\nEVIL=1'}],
                                 [{'key': 'A', 'value': '1'}, {'key': 'A', 'value': '2'}]])
def test_invalid_settings_never_start_a_container(monkeypatch, env):
    calls = []
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    monkeypatch.setattr(main, 'docker', fake_docker(calls))
    assert client.post('/services', headers=TOKEN, json={'name': 'Test', 'image': 'nginx:latest', 'env': env}).status_code == 422
    assert not any(args[0] == 'run' for args in calls)


def test_image_requirements_combine_metadata_and_checked_templates(monkeypatch):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    def fake(*args, **kwargs):
        if args[3] == '{{json .Config.ExposedPorts}}':
            return '{"3002/tcp":{}}'
        return json.dumps({'Volumes': {'/var/lib/app': {}}, 'Env': ['PATH=/bin', 'TOKEN=default-value']})
    monkeypatch.setattr(main, 'docker', fake)
    info = client.post('/image', headers=TOKEN, json={'image': 'traceapps/lifttrace:latest'}).json()
    assert info['ports'] == [3002] and info['volumes'] == ['/var/lib/app'] and info['env'] == ['TOKEN']
    assert [v['target'] for v in info['recipe']['volumes']] == ['/data/db', '/data/uploads']
    assert 'default-value' not in json.dumps(info)
    nutri = client.post('/image', headers=TOKEN, json={'image': 'ghcr.io/traceapps/nutritrace:latest'}).json()['recipe']
    assert nutri['title'] == 'NutriTrace' and [v['target'] for v in nutri['volumes']] == ['/data/db', '/data/uploads']
    values = {entry['key']: entry['value'] for entry in nutri['env']}
    assert values['DB_PATH'] == '/data/db/nutritrace.db' and values['INSECURE_COOKIES'] == '1' and 'JWT_SECRET' in values
    assert info['recipe']['title'] == 'LiftTrace' and info['recipe']['env'][0]['value'] == '/data/db/lifttrace.db'
    assert client.post('/image', headers=TOKEN, json={'image': 'nginx:latest'}).json()['recipe'] is None
    assert client.post('/image', json={'image': 'nginx:latest'}).status_code == 403


def test_logs_come_from_managed_services_only_and_hide_secrets(monkeypatch):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    service_id = 'dkhub-' + 'a' * 32
    output = ('2026-11-26T13:00:00.1Z \x1b[32mPOST /login password=hunter2 ok\x1b[0m\n'
              '2026-11-26T13:00:01.1Z {"token":"abc.def","msg":"Küche"}\n'
              '2026-11-26T13:00:02.1Z Authorization: Bearer xyz123\n')
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        return main.subprocess.CompletedProcess(args, 0, output)
    monkeypatch.setattr(main.subprocess, 'run', run)
    monkeypatch.setattr(main, 'inspect_service', lambda _: {})
    assert client.get(f'/services/{service_id}/logs').status_code == 403
    lines = client.get(f'/services/{service_id}/logs', headers=TOKEN).json()['lines']
    text = '\n'.join(lines)
    assert 'POST /login password=*** ok' in text and 'Küche' in text and '\x1b' not in text
    assert not any(secret in text for secret in ('hunter2', 'abc.def', 'xyz123'))
    assert calls[0][:2] == ['docker', 'logs']
    def unknown(_):
        raise main.HTTPException(404, 'Service not found')
    monkeypatch.setattr(main, 'inspect_service', unknown)
    assert client.get('/services/other/logs', headers=TOKEN).status_code == 404
    assert len(calls) == 1


def config_docker(calls, diff='', mounts=None, fail_run=False, status='running', files=None):
    service_id = 'dkhub-' + 'a' * 32
    item = {'Name': '/' + service_id, 'Image': 'sha256:abc', 'State': {'Status': status},
            'Config': {'Image': 'app:latest', 'Env': ['PATH=/bin', 'JWT_SECRET=geheim', 'MODE=a'],
                       'Labels': {'io.dkhub.director': 'managed', 'io.dkhub.name': 'App', 'io.dkhub.port': '80',
                                  'io.dkhub.host-ip': '127.0.0.1', 'io.dkhub.host-port': '25000'}},
            'Mounts': mounts or [], 'NetworkSettings': {'Ports': {'80/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '25000'}]}},
            'HostConfig': {}}
    def fake(*args, **kwargs):
        calls.append(args)
        if args[:2] == ('image', 'inspect'):
            return json.dumps(['PATH=/bin'])
        if args[0] == 'inspect':
            return json.dumps([item])
        if args[0] == 'diff':
            return diff
        if args[0] == 'run':
            files.append(open(args[args.index('--env-file') + 1], encoding='utf-8').read()) if files is not None else None
            if fail_run:
                raise main.HTTPException(502, 'Docker konnte die Aktion nicht ausführen.')
        if args[0] == 'ps':
            return ''
        return ''
    return service_id, fake


def setup_config(monkeypatch, calls, **options):
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    service_id, fake = config_docker(calls, **options)
    monkeypatch.setattr(main, 'docker', fake)
    monkeypatch.setattr(main, 'storage_issue', lambda *args, **kwargs: None)
    monkeypatch.setattr(main, 'load_definition', lambda *args, **kwargs: None)
    return service_id


def test_config_hides_secrets_and_ignores_throwaway_files(monkeypatch):
    calls = []
    volume = {'Type': 'volume', 'Name': 'dkhub-' + 'a' * 32 + '.data', 'Destination': '/data/db'}
    service_id = setup_config(monkeypatch, calls, mounts=[volume],
                              diff='A /data\nA /data/db\nA /run/nginx.pid\nA /var/cache/x\nC /app\nA /app/uploads\nA /app/uploads/photo.jpg\n')
    config = client.get(f'/services/{service_id}/config', headers=TOKEN).json()
    assert config['env'] == [{'key': 'JWT_SECRET', 'value': None, 'secret': True}, {'key': 'MODE', 'value': 'a', 'secret': False}]
    assert config['data'] == ['/app/uploads/photo.jpg']
    assert 'geheim' not in json.dumps(config)


def test_new_settings_keep_secrets_port_and_volumes_and_remove_the_old_container(monkeypatch):
    calls, files = [], []
    volume = {'Type': 'volume', 'Name': 'dkhub-' + 'a' * 32 + '.data', 'Destination': '/data/db'}
    service_id = setup_config(monkeypatch, calls, mounts=[volume], files=files)
    body = {'env': [{'key': 'JWT_SECRET', 'value': None}, {'key': 'MCP_ENABLED', 'value': '1'}]}
    response = client.post(f'/services/{service_id}/config', headers=TOKEN, json=body)
    assert response.status_code == 200, response.text
    assert response.json()['previous'] is None
    assert files == ['JWT_SECRET=geheim\nMCP_ENABLED=1\n']
    run = next(args for args in calls if args[0] == 'run')
    assert run[run.index('--publish') + 1] == '127.0.0.1:25000:80'
    assert run[run.index('--mount') + 1].endswith('.data,dst=/data/db,volume-nocopy')
    steps = [args[0] for args in calls if args[0] in {'stop', 'rename', 'run', 'rm', 'start'}]
    assert steps == ['stop', 'rename', 'run', 'rm']


def test_data_outside_volumes_needs_consent_and_keeps_the_old_container(monkeypatch):
    calls, files = [], []
    service_id = setup_config(monkeypatch, calls, diff='A /app/app.db\n', files=files)
    path = f'/services/{service_id}/config'
    assert client.post(path, headers=TOKEN, json={'env': []}).status_code == 409
    assert not any(args[0] in {'stop', 'rename', 'run', 'rm'} for args in calls)
    response = client.post(path, headers=TOKEN, json={'env': [{'key': 'A', 'value': '1'}], 'accept_data_loss': True})
    assert response.status_code == 200 and response.json()['previous'].startswith(service_id + '-alt-')
    assert not any(args[0] == 'rm' for args in calls)


def test_a_failed_start_brings_the_previous_container_back(monkeypatch):
    calls = []
    service_id = setup_config(monkeypatch, calls, fail_run=True)
    response = client.post(f'/services/{service_id}/config', headers=TOKEN, json={'env': [{'key': 'A', 'value': '1'}]})
    assert response.status_code == 502 and 'bisherige Konfiguration läuft weiter' in response.json()['detail']
    renames = [args for args in calls if args[0] == 'rename']
    assert renames[1] == ('rename', renames[0][2], service_id)
    assert [args[0] for args in calls][-1] == 'start'
    assert client.post(f'/services/{service_id}/config', headers=TOKEN, json={'env': [{'key': 'NEU', 'value': None}]}).status_code == 422


@pytest.mark.skipif(os.environ.get('DKDIRECTOR_DOCKER_TEST') != '1', reason='disposable Docker runner required')
def test_real_repeat_install_uninstall_and_leftovers(tmp_path, monkeypatch):
    from uuid import uuid4
    from director.volumes import DockerVolumes
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    monkeypatch.setenv('DKDIRECTOR_DATA_DIR', str(tmp_path))
    helper = os.environ.get('DKHUB_TEST_DOCKER_IMAGE', 'alpine:3.22')
    monkeypatch.setenv('DKDIRECTOR_BACKUP_IMAGE', helper)
    engine = DockerVolumes(helper)
    install_id = uuid4().hex
    service_id = 'dkhub-' + install_id
    body = {'install_id': install_id, 'name': 'Uninstall', 'image': 'traefik/whoami:v1.10.4', 'port': 80,
            'volumes': [{'key': 'data', 'target': '/srv/data'}]}
    try:
        first = client.post('/services', headers=TOKEN, json=body)
        assert first.status_code == 201, first.text
        again = client.post('/services', headers=TOKEN, json=body)
        assert again.status_code == 201 and again.json()['existing'] and again.json()['host_port'] == first.json()['host_port']
        assert len(engine.run('ps', '-a', '--filter', f'name=^/{service_id}$', '--format', '{{.Names}}').split()) == 1
        kept = client.delete(f'/services/{service_id}?data=keep', headers=TOKEN)
        assert kept.status_code == 200 and kept.json()['volumes'] == [service_id + '.data']
        assert service_id + '.data' in engine.names()
        leftover = next(entry for entry in client.get('/leftovers', headers=TOKEN).json() if entry['service_id'] == service_id)
        assert leftover['volumes'] == [service_id + '.data'] and leftover['definition'] and leftover['name'] == 'Uninstall'
        assert client.delete(f'/leftovers/{service_id}', headers=TOKEN).status_code == 200
        assert service_id + '.data' not in engine.names()
    finally:
        subprocess.run(['docker', 'rm', '-f', service_id], capture_output=True)
        subprocess.run(['docker', 'volume', 'rm', service_id + '.data'], capture_output=True)


def test_a_stopped_docker_daemon_is_reported_as_unavailable(monkeypatch):
    # The text the Windows CLI printed on the audit host while Docker Desktop was closed.
    stderr = ('failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine; '
              'check if the path is correct and if the daemon is running')
    monkeypatch.setattr(main.subprocess, 'run', lambda args, **kwargs: main.subprocess.CompletedProcess(args, 1, '', stderr))
    with pytest.raises(main.HTTPException) as error:
        main.docker('ps')
    assert error.value.status_code == 503 and 'Docker Desktop' in error.value.detail
    monkeypatch.setattr(main.subprocess, 'run', lambda args, **kwargs: main.subprocess.CompletedProcess(args, 1, '', 'No such image'))
    with pytest.raises(main.HTTPException) as error:
        main.docker('image', 'inspect', 'x:1')
    assert error.value.status_code == 502


@pytest.mark.skipif(os.environ.get('DKDIRECTOR_DOCKER_TEST') != '1', reason='disposable Docker runner required')
def test_real_adopt_moves_container_data_into_a_volume(tmp_path, monkeypatch):
    from uuid import uuid4
    from director.volumes import DockerVolumes, Volume
    monkeypatch.setenv('DKDIRECTOR_TOKEN', 'test-token')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    monkeypatch.setenv('DKDIRECTOR_DATA_DIR', str(tmp_path))
    helper = os.environ.get('DKHUB_TEST_DOCKER_IMAGE', 'alpine:3.22')
    monkeypatch.setenv('DKDIRECTOR_BACKUP_IMAGE', helper)
    engine = DockerVolumes(helper)
    service_id = None
    try:
        installed = client.post('/services', headers=TOKEN, json={'install_id': uuid4().hex, 'name': 'Adopt',
                                                                   'image': 'traefik/whoami:v1.10.4', 'port': 80})
        assert installed.status_code == 201, installed.text
        service_id = installed.json()['id']
        for name, text in (('app.db', 'database'), ('app.db-wal', 'wal')):
            (tmp_path / name).write_text(text, encoding='ascii')
            subprocess.run(['docker', 'cp', str(tmp_path / name), f'{service_id}:/{name}'], check=True, capture_output=True)
        subprocess.run(['docker', 'cp', str(tmp_path), f'{service_id}:/uploads'], check=True, capture_output=True)
        body = {'volumes': [{'key': 'db', 'target': '/data/db', 'sources': ['/app.db', '/app.db-wal', '/app.db-shm']},
                            {'key': 'uploads', 'target': '/data/uploads', 'sources': ['/uploads']}],
                'env': [{'key': 'DB_PATH', 'value': '/data/db/app.db'}]}
        adopted = client.post(f'/services/{service_id}/volumes/adopt', headers=TOKEN, json=body)
        assert adopted.status_code == 200, adopted.text
        result = adopted.json()
        assert result['state'] == 'running' and result['host_port'] == installed.json()['host_port']
        assert result['previous'].startswith(service_id + '-alt-')
        assert {v['key'] for v in result['volumes']} == {'db', 'uploads'}
        db = Volume(service_id, 'db', '/data/db')
        engine.helper(db, 'sh', '-ec', 'test "$(cat /data/app.db)" = database && test "$(cat /data/app.db-wal)" = wal', readonly=True)
        engine.helper(Volume(service_id, 'uploads', '/data/uploads'), 'sh', '-ec', 'test "$(cat /data/app.db)" = database', readonly=True)
        env = json.loads(subprocess.run(['docker', 'inspect', '--format', '{{json .Config.Env}}', service_id],
                                        check=True, capture_output=True, text=True).stdout)
        assert 'DB_PATH=/data/db/app.db' in env
        assert service_data.load_definition(service_id)[1] == [db, Volume(service_id, 'uploads', '/data/uploads')]
        again = client.post(f'/services/{service_id}/volumes/adopt', headers=TOKEN, json=body)
        assert again.status_code == 422  # The paths are taken now.
    finally:
        if service_id:
            names = subprocess.run(['docker', 'ps', '-a', '--format', '{{.Names}}'], capture_output=True, text=True).stdout.split()
            for name in names:
                if name.startswith(service_id):
                    subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
            for key in ('db', 'uploads'):
                subprocess.run(['docker', 'volume', 'rm', f'{service_id}.{key}'], capture_output=True)
