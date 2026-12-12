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
