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


def collect_comments(config, path):
    return {
        str(note["id"]): {"author": note["author"]["username"], "body": note["body"]}
        for note in gitlab_pages(config, f"{path}/notes", order_by="created_at", sort="asc")
        if not note["system"]
    }


def collect_merge_requests(config, issue_path, cache):
    merge_requests = {}
    for mr in gitlab_pages(config, f"{issue_path}/related_merge_requests"):
        if mr["state"] != "opened":
            continue
        assignees = mr.get("assignees")
        if assignees is None:
            assignees = [mr["assignee"]] if mr.get("assignee") else []
        if not any(user["id"] == config.user_id for user in assignees):
            continue
        key = str(mr["id"])
        if key not in cache:
            path = f"projects/{mr['project_id']}/merge_requests/{mr['iid']}"
            approvals = request(f"{config.gitlab_url}/api/v4/{path}/approvals",
                                {"PRIVATE-TOKEN": config.gitlab_token})
            cache[key] = dict(
                reference=mr.get("references", {}).get("full", f"!{mr['iid']}"),
                title=mr["title"], url=mr["web_url"],
                comments=collect_comments(config, path),
                approvals={str(entry["user"]["id"]): entry["user"]["username"]
                           for entry in approvals["approved_by"]},
            )
        merge_requests[key] = cache[key]
    return merge_requests


def collect(config):
    issues = {}
    mr_cache = {}
    for issue in gitlab_pages(config, "issues", scope="all", state="opened",
                              assignee_id=config.user_id, order_by="created_at", sort="asc"):
        path = f"projects/{issue['project_id']}/issues/{issue['iid']}"
        issues[str(issue["id"])] = dict(
            task=issue["references"]["full"], url=issue["web_url"],
            title=issue["title"], labels=sorted(set(issue["labels"])),
            comments=collect_comments(config, path),
            merge_requests=collect_merge_requests(config, path, mr_cache),
        )
    return issues
