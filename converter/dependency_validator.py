def _dependency_key(dependency, source_file):
    name = str(dependency or "").strip().casefold()
    path = str(source_file or "").replace("\\", "/").casefold()
    return name, path


def validate_dependency_mappings(mapping_results, dependencies=None):
    """Summarize dependency mappings and items that need human review."""
    warnings = []
    if not isinstance(mapping_results, list):
        warnings.append("Dependency mapping results must be provided as a list.")
        mapping_results = []
    if dependencies is None:
        dependencies = []
    elif not isinstance(dependencies, list):
        warnings.append("Detected dependencies must be provided as a list.")
        dependencies = []
    by_key = {}

    for item in mapping_results:
        if not isinstance(item, dict):
            warnings.append("Ignored a malformed dependency mapping record.")
            continue
        key = _dependency_key(
            item.get("source_dependency"),
            item.get("source_file")
        )
        by_key[key] = item

    reviewed = []
    seen = set()

    for item in mapping_results:
        if not isinstance(item, dict):
            continue
        name = item.get("source_dependency")
        source_file = item.get("source_file")
        key = _dependency_key(name, source_file)
        if key in seen:
            continue
        seen.add(key)

        status_text = str(item.get("status", "")).casefold()
        target = item.get("target_dependency")
        is_mapped = (
            "equivalent candidate found" in status_text
            and isinstance(target, str)
            and target.strip()
            and "manual review" not in target.casefold()
        )
        manual_review = (
            "manual review" in status_text
            or "no mapping" in status_text
            or (
                isinstance(target, str)
                and "manual review" in target.casefold()
            )
        )
        classification = "mapped" if is_mapped else "unmapped"
        reviewed.append({
            "source_dependency": name or "Unknown dependency",
            "source_file": source_file or "",
            "target_dependency": target or "",
            "classification": classification,
            "manual_reviewable": manual_review or not is_mapped,
            "message": (
                "Candidate mapping found; verify it is compatible."
                if is_mapped
                else "No reliable mapping candidate was found."
            )
        })

    for item in dependencies:
        if not isinstance(item, dict):
            warnings.append("Ignored a malformed detected dependency record.")
            continue
        name = item.get("dependency")
        source_file = item.get("file")
        key = _dependency_key(name, source_file)
        if key in by_key or key in seen:
            continue
        seen.add(key)
        reviewed.append({
            "source_dependency": name or "Unknown dependency",
            "source_file": source_file or "",
            "target_dependency": "",
            "classification": "unmapped",
            "manual_reviewable": True,
            "message": "Dependency has no mapping result; manual review is recommended."
        })

    mapped = [
        item for item in reviewed
        if item["classification"] == "mapped"
    ]
    unmapped = [
        item for item in reviewed
        if item["classification"] == "unmapped"
    ]
    manual_review = [
        item for item in reviewed
        if item["manual_reviewable"]
    ]

    return {
        "summary": {
            "total": len(reviewed),
            "mapped": len(mapped),
            "unmapped": len(unmapped),
            "manual_reviewable": len(manual_review)
        },
        "dependencies": reviewed,
        "mapped": mapped,
        "unmapped": unmapped,
        "manual_reviewable": manual_review,
        "warnings": warnings,
        "limitations": [
            "Equivalent candidates are suggestions, not guaranteed compatible replacements."
        ]
    }
