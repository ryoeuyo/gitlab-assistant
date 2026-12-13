def comment_changes(before, after, issue_url):
    changes = []
    for note_id in sorted(before.keys() | after.keys(), key=int):
        old = before.get(note_id)
        new = after.get(note_id)
        if old == new:
            continue
        url = f"{issue_url}#note_{note_id}"
        if new is None:
            changes.append(dict(kind="removed", author=old["author"]))
        else:
            changes.append(dict(kind="added" if old is None else "edited", url=url, **new))
    return changes


def merge_request_changes(before, after):
    result = []
    for key in sorted(after, key=int):
        mr = after[key]
        old = before.get(key)
        entry = {field: mr[field] for field in ("reference", "title", "url")}
        if old is None:
            result.append(dict(entry, kind="appeared", approvals=sorted(mr["approvals"].values())))
            continue
        comments = comment_changes(old["comments"], mr["comments"], mr["url"])
        approvals = mr["approvals"]
        previous_approvals = old["approvals"]
        added = sorted(approvals[user] for user in approvals.keys() - previous_approvals.keys())
        removed = sorted(previous_approvals[user]
                         for user in previous_approvals.keys() - approvals.keys())
        if comments or added or removed or old["title"] != mr["title"]:
            result.append(dict(entry, kind="updated", comments=comments,
                               approvals_added=added, approvals_removed=removed,
                               title_changed=old["title"] != mr["title"]))
    return result


def diff(previous, current):
    result = []
    for key in sorted(previous.keys() | current.keys(), key=int):
        old = previous.get(key)
        new = current.get(key)
        issue = new or old
        entry = {"task": issue["task"], "url": issue["url"]}
        if old is None or new is None:
            if new and new.get("merge_requests"):
                entry["merge_requests"] = merge_request_changes({}, new["merge_requests"])
            result.append(dict(entry, kind="appeared" if new else "left_scope", title=issue["title"]))
            continue
        changes = {}
        if old["title"] != new["title"]:
            changes["title"] = {"before": old["title"], "after": new["title"]}
        before, after = set(old["labels"]), set(new["labels"])
        if before != after:
            changes["labels"] = {"added": sorted(after - before), "removed": sorted(before - after)}
        if "comments" in old:
            comments = comment_changes(old["comments"], new.get("comments", {}), issue["url"])
            if comments:
                changes["comments"] = comments
        if "merge_requests" in old:
            mrs = merge_request_changes(old["merge_requests"], new.get("merge_requests", {}))
            if mrs:
                entry.update(title=issue["title"], merge_requests=mrs)
        if changes or "merge_requests" in entry:
            result.append(dict(entry, kind="updated", changes=changes))
    return result
