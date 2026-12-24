
from pathlib import PurePosixPath

from converter.translator import convert_code


SOURCE_EXTENSIONS = {
    ".py": "Python",
    ".rs": "Rust",
    ".java": "Java",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".h": "C++",
    ".hpp": "C++"
}

TARGET_EXTENSIONS = {
    "Python": ".py",
    "Rust": ".rs",
    "Java": ".java",
    "C++": ".cpp"
}

MAX_CONTEXT_SIZE = 50_000


def build_project_context(related_files):
    """Convert related-file records into a bounded context string."""

    if not isinstance(related_files, list):
        return ""

    context_parts = []
    total_size = 0

    for file in related_files:

        if not isinstance(file, dict):
            continue

        path = str(file.get("path", "unknown"))
        language = str(file.get("language", "Unknown"))
        content = file.get("content")

        if not isinstance(content, str) or not content.strip():
            continue

        section = (
            f"\n--- RELATED FILE: {path} "
            f"({language}) ---\n{content}\n"
        )

        remaining = MAX_CONTEXT_SIZE - total_size

        if remaining <= 0:
            break

        section = section[:remaining]

        context_parts.append(section)
        total_size += len(section)

    return "\n".join(context_parts)


def convert_project_file(
    file_info,
    source_language,
    target_language,
    enable_translation=False
):

    path = file_info.get(
        "path",
        file_info.get("original_path", "unknown")
    )

    content = file_info.get("content")

    if content is None:
        content = file_info.get("original_content")

    result = {
        "original_path": path,
        "target_path": file_info.get("target_path", path),
        "source_language": source_language,
        "target_language": target_language,
        "converted_content": None,
        "status": "Not processed",
        "error": None,
        "project_context_used": False
    }

    # Validate path
    safe_path = PurePosixPath(
        str(path).replace("\\", "/")
    )

    if (
        safe_path.is_absolute()
        or ".." in safe_path.parts
        or not safe_path.parts
        or "\x00" in str(path)
        or (safe_path.parts and safe_path.parts[0].endswith(":"))
    ):
        result["status"] = "Skipped: unsafe file path"
        return result

    # Validate content
    if content is None:
        result["status"] = "Skipped: unreadable file"
        return result

    if not isinstance(content, str):
        result["status"] = "Skipped: invalid file content"
        return result

    if not content.strip():
        result["status"] = "Skipped: empty file"
        return result

    if len(content.encode("utf-8")) > 100_000:
        result["status"] = "Skipped: file too large"
        return result

    # Validate language selection
    if source_language not in SOURCE_EXTENSIONS.values():
        result["status"] = "Skipped: unsupported source language"
        return result

    if target_language not in TARGET_EXTENSIONS:
        result["status"] = "Skipped: unsupported target language"
        return result

    if source_language == target_language:
        result["status"] = "Skipped: same language"
        return result

    detected_language = SOURCE_EXTENSIONS.get(
        safe_path.suffix.lower()
    )

    if detected_language != source_language:
        result["status"] = "Skipped: language mismatch"
        return result

    if not enable_translation:
        result["status"] = "Waiting for translation provider"
        return result

    try:

        coordinated_context = file_info.get("coordinated_context")
        if isinstance(coordinated_context, list):
            project_context = build_project_context(
                coordinated_context
            )
        else:
            project_context = build_project_context(
                file_info.get("related_files", [])
            )

        converted = convert_code(
            content,
            source_language,
            target_language,
            project_context=project_context or None
        )

        if not isinstance(converted, str) or not converted.strip():
            raise ValueError(
                "Translation provider returned empty code."
            )

        target_extension = TARGET_EXTENSIONS[target_language]

        explicit_target_path = file_info.get("original_target_path")

        if (
            isinstance(explicit_target_path, str)
            and explicit_target_path.strip()
        ):
            target_path = explicit_target_path
        else:
            target_path = str(
                safe_path.with_suffix(target_extension)
            )

        result["target_path"] = target_path
        result["converted_content"] = converted
        result["project_context_used"] = bool(project_context)
        result["status"] = "Converted"

    except Exception as error:

        result["status"] = "Conversion failed"
        result["error"] = str(error)

    return result


def convert_project_files(
    project_files,
    source_language,
    target_language,
    enable_translation=True
):

    results = []

    if not isinstance(project_files, list):
        raise ValueError("Project files must be a list.")

    if len(project_files) > 100:
        raise ValueError(
            "Maximum 100 files can be converted in one batch."
        )

    for file_info in project_files:

        try:
            result = convert_project_file(
                file_info,
                source_language,
                target_language,
                enable_translation
            )

        except Exception as error:

            result = {
                "original_path": file_info.get("path", "unknown"),
                "target_path": file_info.get("path", "unknown"),
                "source_language": source_language,
                "target_language": target_language,
                "converted_content": None,
                "status": "Conversion failed",
                "error": str(error),
                "project_context_used": False
            }

        results.append(result)

    return results


def get_engine_summary(results):

    total = len(results)

    converted = sum(
        1 for item in results
        if item["status"] == "Converted"
    )

    failed = sum(
        1 for item in results
        if item["status"] == "Conversion failed"
    )

    skipped = sum(
        1 for item in results
        if item["status"].startswith("Skipped")
    )

    waiting = sum(
        1 for item in results
        if item["status"] == "Waiting for translation provider"
    )

    context_used = sum(
        1 for item in results
        if item.get("project_context_used", False)
    )

    return {
        "total_files": total,
        "converted": converted,
        "failed": failed,
        "skipped": skipped,
        "waiting": waiting,
        "context_used": context_used,
        "success_rate": round(
            converted / total * 100, 2
        ) if total else 0
    }
