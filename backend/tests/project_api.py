def update_project(client, path, *, json):
    response = client.get(path)
    return client.put(path, headers={"If-Match": response.headers["ETag"]}, json=json)


def review_polish(client, path, *, json):
    response = client.get(path.removesuffix("/polish/review"))
    return client.post(path, headers={"If-Match": response.headers["ETag"]}, json=json)
