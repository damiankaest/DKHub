import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from fastapi.testclient import TestClient

import main
import mcp_assistant
import mcp_client

SERVICE = 'dkhub-' + 'a' * 32
TOKEN = 'lt_pat_test_token'
HEADERS = {'Origin': 'http://testserver', 'X-DKHub-Admin': 'secret'}
client = TestClient(main.app)


class Mcp(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *args):
        pass

    def reply(self, status, body, kind='application/json'):
        raw = body.encode()
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/off':
            return self.reply(404, '{"error":"MCP not enabled on this server"}')
        if self.path == '/moved':
            self.send_response(302)
            self.send_header('Location', '/api/mcp')
            return self.end_headers()
        if self.path != '/api/mcp':
            return self.reply(404, '<html>', 'text/html')
        if self.headers.get('Authorization') != 'Bearer ' + TOKEN:
            return self.reply(401, '{"error":"Token required"}')
        Mcp.calls.append((message['method'], message.get('params')))
        if 'id' not in message:
            return self.reply(202, '')
        result = {'initialize': {'protocolVersion': '2025-03-26'},
                  'tools/list': {'tools': [
                      {'name': 'get_records', 'description': 'Personal records', 'inputSchema': {'type': 'object', 'properties': {}}},
                      {'name': 'log_set', 'description': 'Write a set'},
                      {'name': 'delete_workout', 'description': 'Delete'},
                      {'name': 'get_and_wipe', 'description': 'Looks like reading', 'annotations': {'destructiveHint': True}}]},
                  'tools/call': {'content': [{'type': 'text', 'text': '{"bench": 80}'}]}}[message['method']]
        # Streamable HTTP servers may answer as an event stream.
        self.reply(200, 'event: message\ndata: ' + json.dumps({'jsonrpc': '2.0', 'id': message['id'], 'result': result}) + '\n\n', 'text/event-stream')


@pytest.fixture
def app_server(tmp_path, monkeypatch):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Mcp)
    Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    Mcp.calls = []
    monkeypatch.setenv('DKHUB_ADMIN_PASSWORD', 'secret')
    monkeypatch.setenv('DKDIRECTOR_BIND_IP', '127.0.0.1')
    monkeypatch.setenv('DKHUB_MCP_FILE', str(tmp_path / 'mcp.json'))
    monkeypatch.delenv('DKHUB_MCP_NO_AUTH', raising=False)
    service = {'id': SERVICE, 'name': 'LiftTrace', 'image': 'lift:latest', 'state': 'running', 'host_ip': '127.0.0.1', 'host_port': port}
    monkeypatch.setattr(main, 'director_request', lambda *args: [service])
    yield service, f'http://127.0.0.1:{port}'
    server.shutdown()


def test_probe_tells_offered_disabled_and_absent_apart(app_server):
    _, base = app_server
    assert mcp_client.probe(base + '/api/mcp') == 'available'
    assert mcp_client.probe(base + '/off') == 'disabled'
    assert mcp_client.probe(base + '/other') == 'none'
    with pytest.raises(mcp_client.McpError):
        mcp_client.Client(base + '/moved', TOKEN).connect()
    assert Mcp.calls == []


def test_app_data_needs_the_password_even_without_hub_auth(app_server, monkeypatch):
    monkeypatch.setenv('DKHUB_NO_AUTH', '1')
    path = f'/api/mcp/{SERVICE}/connect'
    assert client.post(path, json={'token': TOKEN}, headers={'Origin': 'http://testserver'}).status_code == 403
    assert client.post('/api/chat/apps', json={'message': 'Hallo'}).status_code == 403
    monkeypatch.delenv('DKHUB_ADMIN_PASSWORD')
    response = client.post(path, json={'token': TOKEN}, headers=HEADERS)
    assert response.status_code == 503 and 'DKHUB_ADMIN_PASSWORD' in response.json()['detail']


def test_connect_stores_the_token_only_after_it_works_and_never_returns_it(app_server):
    path = f'/api/mcp/{SERVICE}'
    assert client.post(path + '/connect', json={'token': 'wrong-token-123'}, headers=HEADERS).status_code == 422
    assert not mcp_assistant.store_path().exists()
    response = client.post(path + '/connect', json={'token': TOKEN}, headers=HEADERS)
    assert response.status_code == 200 and TOKEN not in response.text
    assert [(t['name'], t['readOnly']) for t in response.json()['tools']] == [
        ('get_records', True), ('log_set', False), ('delete_workout', False), ('get_and_wipe', False)]
    assert client.post(path + '/probe', headers=HEADERS).json() == {'state': 'available', 'connected': True}
    assert TOKEN not in client.post(path + '/status', headers=HEADERS).text
    assert client.post(path + '/disconnect', headers=HEADERS).json()['connected'] is False
    assert TOKEN not in mcp_assistant.store_path().read_text(encoding='utf-8')


def test_chat_calls_reading_tools_and_passes_results_to_the_model(app_server, monkeypatch):
    service, _ = app_server
    client.post(f'/api/mcp/{SERVICE}/connect', json={'token': TOKEN}, headers=HEADERS)
    client.post('/api/assistant/profile', json={'text': 'Ich trainiere zuhause.'}, headers=HEADERS)
    monkeypatch.setattr(mcp_assistant.settings, 'config', lambda: {'enabled': True, 'openai_key': 'sk-test', 'openai_model': 'm'})
    bodies = []
    def model(key, body):
        bodies.append(json.loads(json.dumps(body)))
        if len(bodies) == 1:
            return {'output': [{'type': 'function_call', 'name': 'a0__get_records', 'call_id': 'c1', 'arguments': '{}'},
                               {'type': 'function_call', 'name': 'a0__log_set', 'call_id': 'c2', 'arguments': '{}'}]}
        return {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'Dein Rekord: 80 kg.'}]}]}
    monkeypatch.setattr(mcp_assistant, 'openai_response', model)
    response = client.post('/api/chat/apps', json={'message': 'Rekord?'}, headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json() == {'reply': 'Dein Rekord: 80 kg.', 'used': [{'app': 'LiftTrace', 'tool': 'get_records'}], 'app_ids': []}
    assert [tool['name'] for tool in bodies[0]['tools']] == ['a0__get_records']
    assert 'Ich trainiere zuhause.' in bodies[0]['instructions'] and TOKEN not in json.dumps(bodies)
    outputs = {item['call_id']: item['output'] for item in bodies[1]['input'] if item.get('type') == 'function_call_output'}
    assert outputs['c1'] == '{"bench": 80}' and 'nicht verfügbar' in outputs['c2']
    assert [method for method, _ in Mcp.calls].count('tools/call') == 1
    # Another image under the same ID never receives the token.
    service['image'] = 'other:latest'
    assert client.post('/api/chat/apps', json={'message': 'Rekord?'}, headers=HEADERS).status_code == 409
