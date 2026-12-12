import httpx2

from app import gateway
from app.gateway import IAIGateway, get_gateway
from app.main import app


def update_project(client, path, *, json):
    response = client.get(path)
    return client.put(path, headers={"If-Match": response.headers["ETag"]}, json=json)


def review_polish(client, path, *, json):
    response = client.get(path.removesuffix("/polish/review"))
    return client.post(path, headers={"If-Match": response.headers["ETag"]}, json=json)


def set_ai_grant(client, path, task, kind, allowed=True):
    item = next(item for item in client.get(path).json()["destinations"] if task in item["tasks"])
    response = client.put(f"{path}/grants/{item['id']}/{kind}", json={"allowed": allowed})
    assert response.status_code == 200, response.text
    return response

def mock_ai_provider(settings, monkeypatch, respond, *, before_admission=None):
    def client(**kwargs):
        if before_admission is not None:
            kwargs["event_hooks"]["request"].insert(0, before_admission)
        return httpx2.Client(transport=httpx2.MockTransport(respond), **kwargs)

    monkeypatch.setattr(gateway, "DefaultHttpxClient", client)
    app.dependency_overrides[get_gateway] = lambda: IAIGateway(settings)
