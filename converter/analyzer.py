
import zipfile
from pathlib import PurePosixPath
from collections import Counter

LANGUAGE_EXTENSIONS = {
    ".py": "Python",
    ".rs": "Rust",
    ".java": "Java",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".h": "C++",
}

CONFIG_FILES = [
    "requirements.txt",
    "pyproject.toml",
    "Cargo.toml",
    "pom.xml",
    "build.gradle",
    "CMakeLists.txt",
    "Makefile"
]

MAX_FILES = 2000
MAX_UNCOMPRESSED_SIZE = 50 * 1024 * 1024


def analyze_project(zip_file):

    if not zipfile.is_zipfile(zip_file):
        raise ValueError("Invalid ZIP file.")

    file_details = []
    language_count = Counter()
    config_found = []

    with zipfile.ZipFile(zip_file, "r") as archive:

        entries = archive.infolist()

        if len(entries) > MAX_FILES:
            raise ValueError("Project contains too many files.")

        total_size = sum(item.file_size for item in entries)

        if total_size > MAX_UNCOMPRESSED_SIZE:
            raise ValueError("Project is too large.")

        for item in entries:

            if item.is_dir():
                continue

            name = item.filename.replace("\\", "/")
            path = PurePosixPath(name)

            if path.is_absolute() or ".." in path.parts:
                raise ValueError("Unsafe ZIP path detected.")

            extension = path.suffix.lower()

            language = LANGUAGE_EXTENSIONS.get(
                extension,
                "Other"
            )

            file_details.append({
                "file": name,
                "language": language
            })

            if language != "Other":
                language_count[language] += 1

            if path.name in CONFIG_FILES:
                config_found.append(path.name)

    if not file_details:
        raise ValueError("ZIP contains no files.")

    detected_language = (
        language_count.most_common(1)[0][0]
        if language_count
        else "Unknown"
    )

    return {
        "total_files": len(file_details),
        "detected_language": detected_language,
        "language_count": dict(language_count),
        "config_files": config_found,
        "files": file_details
    }
