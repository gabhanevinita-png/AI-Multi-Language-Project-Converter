
import zipfile
import stat
from pathlib import PurePosixPath

SOURCE_EXTENSIONS = {
    ".py", ".rs", ".java", ".cpp",
    ".cc", ".cxx", ".h", ".hpp"
}

TEXT_EXTENSIONS = {
    ".txt", ".md", ".toml", ".xml",
    ".json", ".yaml", ".yml", ".gradle",
    ".ini", ".cfg", ".properties"
}

SPECIAL_TEXT_FILES = {
    "Makefile",
    "CMakeLists.txt",
    "Dockerfile",
    ".gitignore"
}

MAX_FILES = 2000
MAX_PROJECT_SIZE = 50 * 1024 * 1024
MAX_TEXT_FILE_SIZE = 2 * 1024 * 1024


def read_project_files(zip_data):

    if not isinstance(zip_data, bytes):
        raise ValueError("ZIP data must be bytes.")

    if len(zip_data) > MAX_PROJECT_SIZE:
        raise ValueError("Uploaded ZIP is too large.")

    if not zipfile.is_zipfile(__import__("io").BytesIO(zip_data)):
        raise ValueError("Invalid ZIP file.")

    project_files = []
    total_size = 0
    seen_paths = set()

    with zipfile.ZipFile(__import__("io").BytesIO(zip_data)) as archive:

        entries = archive.infolist()

        if len(entries) > MAX_FILES:
            raise ValueError("Too many files in project.")

        total_size = sum(item.file_size for item in entries)

        if total_size > MAX_PROJECT_SIZE:
            raise ValueError("Uncompressed project is too large.")

        for item in entries:

            if item.is_dir():
                continue

            if item.flag_bits & 0x1:
                raise ValueError("Encrypted ZIP files are not supported.")

            name = item.filename.replace("\\", "/")
            path = PurePosixPath(name)

            if (
                path.is_absolute()
                or ".." in path.parts
                or (path.parts and path.parts[0].endswith(":"))
                or "\x00" in name
            ):
                raise ValueError(f"Unsafe file path: {name}")

            if stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError(f"Symbolic links are not supported: {name}")

            if name in seen_paths:
                raise ValueError(f"Duplicate file path: {name}")

            seen_paths.add(name)

            extension = path.suffix.lower()

            is_source = extension in SOURCE_EXTENSIONS

            is_text = (
                is_source
                or extension in TEXT_EXTENSIONS
                or path.name in SPECIAL_TEXT_FILES
            )

            file_info = {
                "path": name,
                "extension": extension,
                "is_source_code": is_source,
                "is_text": is_text,
                "content": None,
                "raw_content": None,
                "status": "Unsupported or binary file"
            }

            if not is_text:
                with archive.open(item) as source_file:
                    file_info["raw_content"] = source_file.read()
                project_files.append(file_info)
                continue

            if item.file_size > MAX_TEXT_FILE_SIZE:
                file_info["status"] = "Skipped: file exceeds 2 MB"
                with archive.open(item) as source_file:
                    file_info["raw_content"] = source_file.read()
                project_files.append(file_info)
                continue

            with archive.open(item) as source_file:
                raw_content = source_file.read(MAX_TEXT_FILE_SIZE + 1)

            if len(raw_content) > MAX_TEXT_FILE_SIZE:
                file_info["status"] = "Skipped: file exceeds 2 MB"
                with archive.open(item) as source_file:
                    file_info["raw_content"] = source_file.read()
                project_files.append(file_info)
                continue

            try:
                content = raw_content.decode("utf-8")
            except UnicodeDecodeError:
                file_info["status"] = "Skipped: not valid UTF-8 text"
                with archive.open(item) as source_file:
                    file_info["raw_content"] = source_file.read()
                project_files.append(file_info)
                continue

            if "\x00" in content:
                file_info["status"] = "Skipped: binary content"
                with archive.open(item) as source_file:
                    file_info["raw_content"] = source_file.read()
                project_files.append(file_info)
                continue

            file_info["content"] = content
            file_info["status"] = "Read successfully"

            project_files.append(file_info)

    return project_files
