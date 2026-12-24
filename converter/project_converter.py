
from pathlib import PurePosixPath


SUPPORTED_LANGUAGES = ["Python", "Rust", "Java", "C++"]

LANGUAGE_EXTENSIONS = {
    "Python": ".py",
    "Rust": ".rs",
    "Java": ".java",
    "C++": ".cpp"
}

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

MAX_RELATED_FILES = 5
MAX_FILE_CONTEXT = 8000
MAX_TOTAL_CONTEXT = 30000


def detect_file_language(path):

    extension = PurePosixPath(
        str(path).replace("\\", "/")
    ).suffix.lower()

    return SOURCE_EXTENSIONS.get(extension, "Other")


def get_project_inventory(project_files):
    """Build a lightweight inventory of project files."""

    inventory = []

    for file in project_files:

        path = str(
            file.get("path", "")
        ).replace("\\", "/")

        if not path:
            continue

        inventory.append({
            "path": path,
            "language": detect_file_language(path),
            "extension": PurePosixPath(path).suffix.lower(),
            "is_readable": file.get("content") is not None
        })

    return inventory


def find_related_files(current_path, project_files):
    """Collect source code from relevant project files."""

    current = PurePosixPath(
        str(current_path).replace("\\", "/")
    )

    related = []
    total_context_size = 0

    current_language = detect_file_language(current_path)

    for file in project_files:

        other_path = str(
            file.get("path", "")
        ).replace("\\", "/")

        other = PurePosixPath(other_path)

        if other == current:
            continue

        content = file.get("content")

        if not isinstance(content, str) or not content.strip():
            continue

        language = detect_file_language(other_path)

        if language == "Other":
            continue

        same_directory = other.parent == current.parent
        same_language = language == current_language

        if not same_directory and not same_language:
            continue

        if len(related) >= MAX_RELATED_FILES:
            break

        remaining = MAX_TOTAL_CONTEXT - total_context_size

        if remaining <= 0:
            break

        content = content[:min(MAX_FILE_CONTEXT, remaining)]

        related.append({
            "path": other_path,
            "language": language,
            "content": content
        })

        total_context_size += len(content)

    return related


def prepare_project_conversion(
    project_files,
    source_language,
    target_language
):

    if not isinstance(project_files, list):
        raise ValueError("Project files must be a list.")

    if source_language not in SUPPORTED_LANGUAGES:
        raise ValueError("Unsupported source language.")

    if target_language not in SUPPORTED_LANGUAGES:
        raise ValueError("Unsupported target language.")

    if source_language == target_language:
        raise ValueError(
            "Source and target languages must differ."
        )

    inventory = get_project_inventory(project_files)

    conversion_results = []
    existing_paths = {
        str(file.get("path", "")).replace("\\", "/").casefold()
        for file in project_files
        if isinstance(file, dict) and file.get("path")
    }
    target_paths = set()

    for file in project_files:

        path = str(
            file.get("path", "")
        ).replace("\\", "/")

        content = file.get("content")

        safe_path = PurePosixPath(path)

        result = {
            "path": path,
            "original_path": path,
            "target_path": path,
            "source_language": detect_file_language(path),
            "target_language": target_language,
            "original_content": content,
            "converted_content": None,
            "project_inventory": inventory,
            "related_files": [],
            "status": "Not eligible"
        }

        # Validate file path
        if (
            not path
            or safe_path.is_absolute()
            or ".." in safe_path.parts
            or "\x00" in path
            or (safe_path.parts and safe_path.parts[0].endswith(":"))
        ):
            result["status"] = "Skipped: unsafe file path"

        elif content is None:
            result["status"] = "Skipped: unreadable file"

        elif not isinstance(content, str):
            result["status"] = "Skipped: invalid file content"

        elif detect_file_language(path) == "Other":
            result["status"] = "Preserved: non-source file"

        elif detect_file_language(path) != source_language:
            result["status"] = "Skipped: different source language"

        elif not content.strip():
            result["status"] = "Skipped: empty file"

        else:

            original_path = PurePosixPath(path)

            target_path = str(
                original_path.with_suffix(
                    LANGUAGE_EXTENSIONS[target_language]
                )
            )
            target_path_key = target_path.casefold()

            if (
                target_path_key in target_paths
                or (
                    target_path_key in existing_paths
                    and target_path_key != path.casefold()
                )
            ):

                result["status"] = (
                    "Skipped: duplicate target path"
                )

            else:

                target_paths.add(target_path_key)

                result["target_path"] = target_path

                result["related_files"] = find_related_files(
                    path,
                    project_files
                )

                result["status"] = "Ready for conversion"

        conversion_results.append(result)

    return conversion_results


def get_conversion_summary(results):

    summary = {
        "total_files": len(results),
        "ready_for_conversion": 0,
        "skipped": 0,
        "preserved": 0
    }

    for result in results:

        status = result["status"]

        if status == "Ready for conversion":
            summary["ready_for_conversion"] += 1

        elif status.startswith("Skipped"):
            summary["skipped"] += 1

        elif status.startswith("Preserved"):
            summary["preserved"] += 1

    return summary
