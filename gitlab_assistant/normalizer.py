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


def diff(previous, current):
    result = []
    for key in sorted(previous.keys() | current.keys(), key=int):
        old = previous.get(key)
        new = current.get(key)
        issue = new or old
        entry = {"task": issue["task"], "url": issue["url"]}
        if old is None or new is None:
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
        if changes:
            result.append(dict(entry, kind="updated", changes=changes))
    return result
