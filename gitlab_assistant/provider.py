import json
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, headers=None, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=body, headers={"Content-Type": "application/json", **(headers or {})})
    with build_opener(NoRedirect()).open(req, timeout=60) as response:
        return json.load(response)


def gitlab_pages(config, path, **filters):
    page = 1
    while True:
        params = urlencode(dict(per_page=100, page=page, **filters))
        batch = request(f"{config.gitlab_url}/api/v4/{path}?{params}",
                        {"PRIVATE-TOKEN": config.gitlab_token})
        if not isinstance(batch, list):
            raise ValueError("Некорректный ответ GitLab")
        yield from batch
        if len(batch) < 100:
            return
        page += 1


def collect(config):
    issues = {}
    for issue in gitlab_pages(config, "issues", scope="all", state="opened",
                              assignee_id=config.user_id, order_by="created_at", sort="asc"):
        path = f"projects/{issue['project_id']}/issues/{issue['iid']}/notes"
        comments = {
            str(note["id"]): {"author": note["author"]["username"], "body": note["body"]}
            for note in gitlab_pages(config, path, order_by="created_at", sort="asc")
            if not note["system"]
        }
        issues[str(issue["id"])] = dict(task=issue["references"]["full"], url=issue["web_url"],
                                        title=issue["title"], labels=sorted(set(issue["labels"])),
                                        comments=comments)
    return issues
