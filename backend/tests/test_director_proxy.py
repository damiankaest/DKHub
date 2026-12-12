import pytest
from fastapi.testclient import TestClient
import main

client = TestClient(main.app)
HEADERS = {'Origin':'http://testserver', 'X-DKHub-Admin':'secret'}


def test_backup_proxy_routes_require_admin_and_forward_exact_plan(monkeypatch):
    monkeypatch.setenv("DKHUB_ADMIN_PASSWORD", "secret")
    monkeypatch.setenv("DKHUB_NO_AUTH", "0")
    calls = []

    def director(path, method="GET", payload=None):
        calls.append((path, method, payload))
        return {"ok": True}

    monkeypatch.setattr(main, "director_request", director)
    service_id = "dkhub-" + "a" * 32
    backup_id = "b" * 32
    director_path = f"/services/{service_id}/backups"
    path = "/api/director" + director_path
    restore = f"/{backup_id}/restore"
    plan = {"plan_id": "c" * 32, "confirmation": "RESTORE"}
    assert client.post(path + "/list").status_code == 403
    assert client.post(path + restore, headers=HEADERS,
                       json={**plan, "confirmation": "YES"}).status_code == 422
    assert client.post(path.replace(service_id, "other"), headers=HEADERS).status_code == 404
    assert not calls
    assert client.post(path + "/list", headers=HEADERS).status_code == 200
    assert client.post(path, headers=HEADERS).status_code == 201
    assert client.post(path + restore + "/preview", headers=HEADERS).status_code == 200
    assert client.post(path + restore, headers=HEADERS, json=plan).status_code == 200
    assert calls == [
        (director_path, "GET", None), (director_path, "POST", None),
        (director_path + restore + "/preview", "POST", None),
        (director_path + restore, "POST", plan),
    ]


def test_proxy_requires_admin_and_registers_service(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'CATALOG', tmp_path / 'apps.json')
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '192.168.1.40')
    calls = []
    def director(path, method='GET', payload=None):
        calls.append((path, method, payload))
        return {'id':'dkhub-' + 'a' * 32, 'name':'Test', 'host_port':31231, 'host_ip':'192.168.1.40', 'state':'running'}
    monkeypatch.setattr(main, 'director_request', director)
    payload = {'name':'Test', 'image':'nginx:1.0', 'port':80}
    assert client.post('/api/director/install', json=payload).status_code == 403
    assert not calls
    assert client.post('/api/director/install', json=payload, headers=HEADERS).status_code == 201
    apps = client.get('/api/apps').json()
    assert apps[-1]['url'] == 'http://192.168.1.40:31231'
    assert apps[-1]['name'] == 'Test'
    assert client.post('/api/director/services/other/stop', headers=HEADERS).status_code == 404


def test_tile_is_added_for_a_service_and_later_only_its_address_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'CATALOG', tmp_path / 'apps.json')
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '192.168.1.40')
    service_id = 'dkhub-' + 'b' * 32
    service = {'id':service_id, 'name':'Test', 'image':'nginx:1.0', 'host_port':31231, 'host_ip':'192.168.1.40'}
    monkeypatch.setattr(main, 'director_request', lambda *args: [service])
    path = f'/api/director/services/{service_id}/tile'
    assert client.post(path).status_code == 403
    tile = client.post(path, headers=HEADERS).json()
    assert tile['url'] == 'http://192.168.1.40:31231'
    update = {'name':'Mein Dienst', 'url':tile['url'] + '/admin', 'category':'Zuhause', 'mode':'external'}
    assert client.put('/api/apps/' + tile['id'], json=update, headers=HEADERS).status_code == 200
    service['host_port'] = 25000
    again = client.post(path, headers=HEADERS).json()
    assert (again['name'], again['category'], again['url']) == ('Mein Dienst', 'Zuhause', 'http://192.168.1.40:25000/admin')
    assert sum(item['id'] == tile['id'] for item in client.get('/api/apps').json()) == 1
    service['host_port'] = None
    assert client.post(path, headers=HEADERS).status_code == 409
    assert client.post('/api/director/services/dkhub-' + 'c' * 32 + '/tile', headers=HEADERS).status_code == 404


def test_port_question_adds_no_tile_and_start_syncs_an_outdated_address(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'CATALOG', tmp_path / 'apps.json')
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '192.168.1.40')
    before = client.get('/api/apps').json()
    monkeypatch.setattr(main, 'director_request', lambda *args: {'port_required': True, 'ports': [80, 443]})
    response = client.post('/api/director/install', json={'name':'Test', 'image':'nginx:1.0'}, headers=HEADERS)
    assert response.status_code == 200 and response.json()['ports'] == [80, 443]
    assert client.get('/api/apps').json() == before

    service_id = 'dkhub-' + 'd' * 32
    main.save_service_tile(service_id, 'Test', 'nginx:1.0', 'http://192.168.1.40:50000')
    service = {'id':service_id, 'image':'nginx:1.0', 'host_port':50999, 'host_ip':'192.168.1.40', 'state':'running'}
    monkeypatch.setattr(main, 'director_request', lambda *args: service)
    assert client.post(f'/api/director/services/{service_id}/start', headers=HEADERS).status_code == 200
    assert client.get('/api/apps').json()[-1]['url'] == 'http://192.168.1.40:50999'


def test_director_install_requires_explicit_host_before_docker(tmp_path, monkeypatch):
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.delenv('DKDIRECTOR_BIND_IP', raising=False)
    monkeypatch.setattr(main, 'director_request', lambda *args: pytest.fail('must not contact director'))
    assert client.post('/api/director/install', json={'name':'Test', 'image':'nginx:latest', 'port':80}, headers=HEADERS).status_code == 503


def test_logs_require_admin_and_a_service_id(monkeypatch):
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    calls = []
    monkeypatch.setattr(main, 'director_request', lambda path, *args: calls.append(path) or {'lines': ['x']})
    service_id = 'dkhub-' + 'e' * 32
    assert client.post(f'/api/director/services/{service_id}/logs').status_code == 403
    assert client.post('/api/director/services/other/logs', headers=HEADERS).status_code == 404
    assert client.post(f'/api/director/services/{service_id}/logs', headers=HEADERS).json() == {'lines': ['x']}
    assert calls == [f'/services/{service_id}/logs']


def test_uninstall_removes_tile_and_token_and_asks_for_the_name_before_deleting_data(tmp_path, monkeypatch):
    import mcp_assistant
    monkeypatch.setattr(main, 'CATALOG', tmp_path / 'apps.json')
    monkeypatch.setenv('DKHUB_MCP_FILE', str(tmp_path / 'mcp.json'))
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '192.168.1.40')
    service_id = 'dkhub-' + 'd' * 32
    other = 'dkhub-' + 'e' * 32
    calls = []

    def director(path, method='GET', payload=None):
        calls.append((path, method))
        if path == '/services':
            return [{'id': service_id, 'name': 'LiftTrace', 'image': 'lift:1', 'host_port': 25000, 'host_ip': '192.168.1.40'}]
        return {'id': service_id, 'data': 'keep', 'volumes': [service_id + '.db'], 'containers': [], 'forge_project': None}
    monkeypatch.setattr(main, 'director_request', director)
    main.save_service_tile(service_id, 'LiftTrace', 'lift:1', 'http://192.168.1.40:25000')
    main.save_service_tile(other, 'Other', 'other:1', 'http://192.168.1.40:25001')
    mcp_assistant.save_store({'profile': '', 'services': {service_id: {'token': 't'}, other: {'token': 'u'}}})
    path = f'/api/director/services/{service_id}/uninstall'
    assert client.post(path, json={'data': 'keep'}).status_code == 403
    response = client.post(path, json={'data': 'delete', 'confirm_name': 'falsch'}, headers=HEADERS)
    assert response.status_code == 422 and 'LiftTrace' in response.json()['detail']
    assert (f'/services/{service_id}?data=delete', 'DELETE') not in calls
    assert client.post(path, json={'data': 'keep'}, headers=HEADERS).status_code == 200
    assert calls[-1] == (f'/services/{service_id}?data=keep', 'DELETE')
    assert [app['id'] for app in client.get('/api/apps').json() if app['id'].startswith('director-')] == ['director-' + 'e' * 32]
    assert list(mcp_assistant.load_store()['services']) == [other]
    assert client.post(path, json={'data': 'delete', 'confirm_name': 'LiftTrace'}, headers=HEADERS).status_code == 200
    assert calls[-1] == (f'/services/{service_id}?data=delete', 'DELETE')


def test_uninstalled_forge_service_can_be_published_again(tmp_path, monkeypatch):
    import forge
    monkeypatch.setenv('DKFORGE_ROOT', str(tmp_path / 'forge'))
    project = 'f' * 32
    store = forge.Store(forge.forge_root())
    store.save({'id': project, 'status': 'ready', 'generated': True, 'service_id': 'dkhub-' + project,
                'image': f'dkforge/project-{project}:r' + 'a' * 32, 'image_built': True, 'watch': True,
                'published_image': 'x', 'url': 'http://x', 'tile_id': 'director-' + project})
    forge.forget_deployment(project)
    record = store.read(project)
    assert (record['status'], record['image_built'], record['watch'], record['service_id']) == ('generated', False, False, None)
    assert record['image'] == f'dkforge/project-{project}:v1'
    forge.forget_deployment('0' * 32)  # Unknown projects are ignored.


def test_leftover_and_restore_routes_require_the_password_and_forward(monkeypatch):
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKHUB_NO_AUTH', '1')
    calls = []
    monkeypatch.setattr(main, 'director_request', lambda path, method='GET', payload=None: calls.append((path, method)) or {})
    service_id = 'dkhub-' + 'a' * 32
    generation = 'b' * 32
    routes = [('/api/director/leftovers/list', ('/leftovers', 'GET')),
              (f'/api/director/leftovers/{service_id}/delete', (f'/leftovers/{service_id}', 'DELETE')),
              (f'/api/director/services/{service_id}/backups/restores/list', (f'/services/{service_id}/backups/restores', 'GET')),
              (f'/api/director/services/{service_id}/backups/restores/{generation}/activate',
               (f'/services/{service_id}/backups/restores/{generation}/activate', 'POST'))]
    for path, _ in routes:
        assert client.post(path, headers={'Origin': 'http://testserver'}).status_code == 403
    assert not calls
    for path, expected in routes:
        assert client.post(path, headers=HEADERS).status_code == 200, path
        assert calls[-1] == expected
    assert client.post('/api/director/leftovers/other/delete', headers=HEADERS).status_code == 404
    assert client.post(f'/api/director/leftovers/{service_id}/explode', headers=HEADERS).status_code == 422


def test_host_and_autostart_routes_need_the_password_and_forward(monkeypatch):
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKHUB_NO_AUTH', '1')
    calls = []
    monkeypatch.setattr(main, 'director_request', lambda path, method='GET', payload=None: calls.append((path, method, payload)) or {})
    service_id = 'dkhub-' + 'a' * 32
    routes = [('/api/director/host', None, ('/host', 'GET', None)),
              ('/api/director/host/docker/start', None, ('/host/docker/start', 'POST', {'repair': False})),
              ('/api/director/host/docker/start', {'repair': True}, ('/host/docker/start', 'POST', {'repair': True})),
              ('/api/director/host/autostart', {'enabled': True}, ('/host/autostart', 'POST', {'enabled': True})),
              (f'/api/director/services/{service_id}/autostart', {'enabled': False},
               (f'/services/{service_id}/autostart', 'POST', {'enabled': False}))]
    for path, body, _ in routes:
        assert client.post(path, json=body, headers={'Origin': 'http://testserver'}).status_code == 403
    assert not calls
    for path, body, expected in routes:
        assert client.post(path, json=body, headers=HEADERS).status_code == 200, path
        assert calls[-1] == expected


def test_adopt_route_needs_the_password_and_forwards(monkeypatch):
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKHUB_NO_AUTH', '1')
    calls = []
    monkeypatch.setattr(main, 'director_request', lambda path, method='GET', payload=None: calls.append((path, method, payload)) or {})
    service_id = 'dkhub-' + 'a' * 32
    body = {'volumes': [{'key': 'db', 'target': '/data/db', 'sources': ['/app/app.db']}], 'env': [{'key': 'DB_PATH', 'value': '/data/db/app.db'}]}
    path = f'/api/director/services/{service_id}/volumes/adopt'
    assert client.post(path, json=body, headers={'Origin': 'http://testserver'}).status_code == 403
    assert client.post(path, json=body, headers=HEADERS).status_code == 200
    assert calls == [(f'/services/{service_id}/volumes/adopt', 'POST', body)]


def test_tiles_use_the_public_name_so_links_can_be_shared(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'CATALOG', tmp_path / 'apps.json')
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '192.168.1.40')
    monkeypatch.setenv('DKHUB_PUBLIC_HOST', 'PC-Home.fritz.box')
    service_id = 'dkhub-' + 'b' * 32
    service = {'id': service_id, 'name': 'Mealie', 'image': 'mealie:1', 'host_port': 21097, 'host_ip': '192.168.1.40'}
    monkeypatch.setattr(main, 'director_request', lambda *args: [service])
    assert client.post(f'/api/director/services/{service_id}/tile', headers=HEADERS).json()['url'] == 'http://pc-home.fritz.box:21097'
    assert client.post('/api/director/list', headers=HEADERS).json()[0]['link_host'] == 'pc-home.fritz.box'
    assert main.relink('http://192.168.1.40:20457') == 'http://pc-home.fritz.box:20457'
    monkeypatch.setenv('DKHUB_PUBLIC_HOST', 'bad host/with space')
    assert main.link_host() == '192.168.1.40'


def test_no_auth_accepts_the_public_name_as_host(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'CATALOG', tmp_path / 'apps.json')
    monkeypatch.setenv('DKHUB_NO_AUTH', '1')
    monkeypatch.setenv('DKHUB_PUBLIC_HOST', 'dkhub.fritz.box')
    named = TestClient(main.app, base_url='http://dkhub.fritz.box')
    payload = {'name': 'Link', 'url': 'https://example.com'}
    assert named.post('/api/apps', json=payload, headers={'Origin': 'http://dkhub.fritz.box'}).status_code == 201
    other = TestClient(main.app, base_url='http://evil.example')
    assert other.post('/api/apps', json=payload, headers={'Origin': 'http://evil.example'}).status_code == 403
