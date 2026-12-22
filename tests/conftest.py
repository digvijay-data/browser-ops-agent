import pytest
from playwright.sync_api import sync_playwright

from opsagent.browser import Browser, launch
from opsagent.channels import Scripted
from opsagent.engine import Agent, load_playbook
from opsagent.memory import Memory
from opsagent.portals.app import create_instance
from opsagent.portals.spec import CREDENTIALS
from opsagent.server import LocalServer


@pytest.fixture(scope="session")
def server():
    with LocalServer() as s:
        yield s


@pytest.fixture(scope="session")
def chromium():
    with sync_playwright() as pw:
        browser = launch(pw)
        yield browser
        browser.close()


@pytest.fixture
def go(server, chromium):
    """Run a workflow on a fresh portal and return (result, portal instance, requests put to the person)."""

    def _go(workflow, layout=None, inputs=None, person=None, memory=None, inst=None, **kwargs):
        inst = inst or create_instance(load_playbook(workflow)["portal"], layout)
        channel = Scripted(person or (lambda r: {"approved": True, "by": "test"} if r["kind"] == "approve" else None))
        browser = Browser(f"{server.url}/p/{inst.id}/", playwright_browser=chromium)
        try:
            result = Agent(browser, memory or Memory(), channel, credentials=CREDENTIALS, **kwargs).run(workflow, inputs)
        finally:
            browser.close()
        return result, inst, channel.requests

    return _go
