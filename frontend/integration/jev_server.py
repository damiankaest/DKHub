"""Serve the production app on loopback with no model configured and no keys."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))


def provider(url, key, body):
    """No model is configured in this fixture. Any provider call means the chat asked a server it should not ask."""
    raise AssertionError('The chat called a model provider: ' + url)


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        os.environ.update(DKHUB_ADMIN_PASSWORD='fixture-admin', DKHUB_AI_ENABLED='0',
                          TYPESAFE_API_KEY='', OPENAI_API_KEY='',
                          DKHUB_SETTINGS_FILE=str(Path(tmp)/'settings.json'), DKHUB_APPS_FILE=str(Path(tmp)/'apps.json'),
                          DKHUB_IMAGE_DIR=str(Path(tmp)/'images'),
                          # Never read or watch the state of a Hub that runs on this machine.
                          DKHUB_DATA_DIR=str(Path(tmp)/'data'), DKHUB_MCP_FILE=str(Path(tmp)/'mcp.json'),
                          DKFORGE_ROOT=str(Path(tmp)/'forge'))
        import chat_ai
        import main
        chat_ai.post_json = provider
        uvicorn.run(main.app, host='127.0.0.1', port=4188, log_level='warning')
