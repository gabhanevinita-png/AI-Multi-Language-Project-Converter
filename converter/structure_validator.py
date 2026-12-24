from pathlib import PurePosixPath
import re
import tomllib
import xml.etree.ElementTree as ET


PROJECT_MANIFESTS = {
    "requirements.txt",
    "pyproject.toml",
    "Cargo.toml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "CMakeLists.txt",
    "Makefile"
}

SOURCE_EXTENSIONS = {
    ".py", ".rs", ".java", ".cpp", ".cc", ".cxx", ".h", ".hpp"
}


def validate_rust_project(project_files):
    """Validate Rust manifest syntax and local module references."""
    project_files = project_files if isinstance(project_files, list) else []
    errors = []
    warnings = []
    cargo_manifests = []
    rust_paths = set()

    for item in project_files:
        if not isinstance(item, dict):
            continue
        path = _safe_project_path(item.get("path"))
        content = item.get("content")
        if not path or not isinstance(content, str):
            continue
        name = PurePosixPath(path).name
        if name == "Cargo.toml":
            cargo_manifests.append((path, content))
        if PurePosixPath(path).suffix.lower() == ".rs":
            rust_paths.add(path.casefold())

    if not cargo_manifests:
        warnings.append({
            "code": "missing_cargo_manifest",
            "message": "No Cargo.toml was found in the Rust project."
        })

    for path, content in cargo_manifests:
        try:
            cargo = tomllib.loads(content)
            package = cargo.get("package")
            if not isinstance(package, dict):
                raise ValueError(
                    "A [package] section is required."
                )
            missing_fields = [
                field for field in ("name", "version", "edition")
                if not isinstance(package.get(field), str)
                or not package.get(field).strip()
            ]
            if missing_fields:
                raise ValueError(
                    "Missing required [package] field(s): "
                    + ", ".join(missing_fields)
                )
        except tomllib.TOMLDecodeError as error:
            errors.append({
                "code": "invalid_cargo_manifest",
                "path": path,
                "message": f"Cargo.toml could not be parsed: {error}"
            })
        except ValueError as error:
            errors.append({
                "code": "invalid_cargo_manifest",
                "path": path,
                "message": f"Invalid Cargo.toml: {error}"
            })

    for item in project_files:
        if not isinstance(item, dict):
            continue
        path = _safe_project_path(item.get("path"))
        content = item.get("content")
        if (
            not path
            or not isinstance(content, str)
            or PurePosixPath(path).suffix.lower() != ".rs"
        ):
            continue

        parent = PurePosixPath(path).parent
        for match in re.finditer(
            r"\bmod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;",
            content
        ):
            module = match.group(1)
            candidates = {
                (parent / f"{module}.rs").as_posix().casefold(),
                (parent / module / "mod.rs").as_posix().casefold()
            }
            if not candidates.intersection(rust_paths):
                errors.append({
                    "code": "missing_rust_module",
                    "path": path,
                    "message": (
                        f"Rust module '{module}' has no matching "
                        f"{module}.rs or {module}/mod.rs file."
                    )
                })

    return {
        "status": "issues_found" if errors else (
            "passed_with_warnings" if warnings else "passed"
        ),
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "cargo_manifests": len(cargo_manifests),
            "rust_source_files": len(rust_paths),
            "errors": len(errors),
            "warnings": len(warnings)
        }
    }


def _safe_project_path(value):
    if not isinstance(value, str) or not value.strip():
        return None

    normalized = value.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        path.is_absolute()
        or ".." in path.parts
        or "\x00" in normalized
        or (path.parts and path.parts[0].endswith(":"))
        or not path.parts
    ):
        return None

    return path.as_posix()


def validate_project_structure(project_files, expected_source_paths=None):
    """Validate project-relative paths and basic source/project structure."""
    errors = []
    warnings = []
    if not isinstance(project_files, list):
        errors.append({
            "code": "invalid_project_files",
            "message": "Project files must be provided as a list."
        })
        project_files = []
    if expected_source_paths is None:
        expected_source_paths = []
    elif not isinstance(expected_source_paths, (list, tuple, set)):
        warnings.append({
            "code": "invalid_expected_source_paths",
            "message": "Expected source paths must be provided as a collection."
        })
        expected_source_paths = []
    normalized_paths = []
    path_lookup = {}
    source_paths = set()

    for index, item in enumerate(project_files):
        if not isinstance(item, dict):
            errors.append({
                "code": "invalid_file_record",
                "message": f"Project file entry {index + 1} is not a dictionary."
            })
            continue

        raw_path = item.get("path")
        safe_path = _safe_project_path(raw_path)
        if safe_path is None:
            errors.append({
                "code": "unsafe_path",
                "path": str(raw_path) if raw_path is not None else "",
                "message": "File path is empty or unsafe."
            })
            continue

        key = safe_path.casefold()
        if key in path_lookup:
            errors.append({
                "code": "duplicate_path",
                "path": safe_path,
                "message": (
                    f"Path duplicates {path_lookup[key]} "
                    "after normalization (case-insensitive)."
                )
            })
        else:
            path_lookup[key] = safe_path

        normalized_paths.append(safe_path)
        content = item.get("content")
        if (
            content is not None
            and PurePosixPath(safe_path).suffix.lower() in SOURCE_EXTENSIONS
        ):
            source_paths.add(safe_path.casefold())
        if isinstance(content, str) and not content.strip():
            warnings.append({
                "code": "empty_file",
                "path": safe_path,
                "message": "File is empty."
            })

    manifest_paths = [
        path for path in normalized_paths
        if PurePosixPath(path).name in PROJECT_MANIFESTS
    ]
    if not manifest_paths:
        warnings.append({
            "code": "missing_manifest",
            "message": "No recognized project manifest or build file was found."
        })

    missing_sources = []
    for expected in expected_source_paths or []:
        safe_expected = _safe_project_path(expected)
        if safe_expected is None:
            errors.append({
                "code": "unsafe_expected_source_path",
                "path": str(expected),
                "message": "Expected source file path is empty or unsafe."
            })
        elif safe_expected.casefold() not in source_paths:
            missing_sources.append(safe_expected)
            errors.append({
                "code": "missing_expected_source",
                "path": safe_expected,
                "message": "Expected converted source file is missing."
            })

    return {
        "status": "issues_found" if errors else (
            "passed_with_warnings" if warnings else "passed"
        ),
        "summary": {
            "files_checked": len(project_files),
            "source_files_found": len(source_paths),
            "manifests_found": len(manifest_paths),
            "unsafe_paths": sum(
                error["code"] == "unsafe_path" for error in errors
            ),
            "duplicate_paths": sum(
                error["code"] == "duplicate_path" for error in errors
            ),
            "empty_files": sum(
                warning["code"] == "empty_file" for warning in warnings
            ),
            "missing_expected_sources": len(missing_sources),
            "errors": len(errors),
            "warnings": len(warnings)
        },
        "manifests_found": manifest_paths,
        "errors": errors,
        "warnings": warnings
    }


def validate_java_project(project_files):
    """Validate Java package declarations and public type filenames."""
    project_files = project_files if isinstance(project_files, list) else []
    errors = []
    warnings = []
    pom_count = 0

    for item in project_files:
        if not isinstance(item, dict):
            continue
        path = _safe_project_path(item.get("path"))
        content = item.get("content")
        if not path or not isinstance(content, str):
            continue

        if PurePosixPath(path).name == "pom.xml":
            pom_count += 1
            try:
                ET.fromstring(content)
            except ET.ParseError as error:
                errors.append({
                    "code": "invalid_maven_manifest",
                    "path": path,
                    "message": f"pom.xml could not be parsed: {error}"
                })

        if PurePosixPath(path).suffix.lower() == ".java":
            public_types = re.findall(
                r"\bpublic\s+(?:class|interface|enum|record)\s+"
                r"([A-Za-z_$][\w$]*)",
                content
            )
            filename = PurePosixPath(path).stem
            for type_name in public_types:
                if type_name != filename:
                    errors.append({
                        "code": "java_public_type_filename",
                        "path": path,
                        "message": (
                            f"Public Java type '{type_name}' must match "
                            f"'{type_name}.java', not '{filename}.java'."
                        )
                    })

            package_match = re.search(
                r"^\s*package\s+([\w.]+)\s*;",
                content,
                re.MULTILINE
            )
            if package_match:
                package_path = package_match.group(1).replace(".", "/")
                if "src/main/java/" in path:
                    expected_suffix = "src/main/java/" + package_path + "/"
                    if not path.startswith(expected_suffix):
                        warnings.append({
                            "code": "java_package_path",
                            "path": path,
                            "message": (
                                "Java package declaration does not match "
                                "the src/main/java directory path."
                            )
                        })

    if pom_count == 0:
        warnings.append({
            "code": "missing_maven_manifest",
            "message": "No pom.xml was found in the Java project."
        })

    return {
        "status": "issues_found" if errors else (
            "passed_with_warnings" if warnings else "passed"
        ),
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "pom_manifests": pom_count,
            "errors": len(errors),
            "warnings": len(warnings)
        }
    }


def validate_cpp_project(project_files):
    """Validate CMake and basic C++ header/source consistency."""
    project_files = project_files if isinstance(project_files, list) else []
    errors = []
    warnings = []
    cmake_count = 0
    source_headers = set()
    source_files = set()

    for item in project_files:
        if not isinstance(item, dict):
            continue
        path = _safe_project_path(item.get("path"))
        content = item.get("content")
        if not path or not isinstance(content, str):
            continue

        suffix = PurePosixPath(path).suffix.lower()
        if PurePosixPath(path).name == "CMakeLists.txt":
            cmake_count += 1
            if "project(" not in content:
                errors.append({
                    "code": "invalid_cmake_project",
                    "path": path,
                    "message": "CMakeLists.txt does not declare a project()."
                })
        if suffix in {".h", ".hpp"}:
            source_headers.add(PurePosixPath(path).name.casefold())
        if suffix in {".cpp", ".cc", ".cxx"}:
            source_files.add(path)
            parent = PurePosixPath(path).parent
            for header in re.findall(
                r"^\s*#\s*include\s*[<\"]([^>\"]+)[>\"]",
                content,
                re.MULTILINE
            ):
                if "/" not in header and header.casefold().endswith(
                    (".h", ".hpp")
                ):
                    quoted_candidate = (parent / header).as_posix().casefold()
                    if header.casefold() not in source_headers:
                        if quoted_candidate not in {
                            path.casefold()
                            for path in source_headers
                        }:
                            warnings.append({
                                "code": "unresolved_cpp_header",
                                "path": path,
                                "message": (
                                    f"Quoted/header include '{header}' "
                                    "was not matched to a project header."
                                )
                            })

    if cmake_count == 0:
        warnings.append({
            "code": "missing_cmake_manifest",
            "message": "No CMakeLists.txt was found in the C++ project."
        })

    return {
        "status": "issues_found" if errors else (
            "passed_with_warnings" if warnings else "passed"
        ),
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "cmake_manifests": cmake_count,
            "cpp_source_files": len(source_files),
            "headers": len(source_headers),
            "errors": len(errors),
            "warnings": len(warnings)
        }
    }
