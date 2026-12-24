import ast
import re
import sys
from pathlib import PurePosixPath

from converter.dependency_analyzer import analyze_manifest


SOURCE_LANGUAGES = {
    ".py": "Python",
    ".rs": "Rust",
    ".java": "Java",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".h": "C++",
    ".hpp": "C++"
}

MANIFEST_NAMES = {
    "requirements.txt",
    "pyproject.toml",
    "Cargo.toml",
    "pom.xml"
}

CPP_STANDARD_HEADERS = {
    "algorithm", "array", "atomic", "bitset", "cassert", "cctype",
    "cerrno", "cfenv", "cfloat", "charconv", "chrono", "cinttypes",
    "climits", "clocale", "cmath", "codecvt", "compare", "complex",
    "concepts", "condition_variable", "coroutine", "csetjmp", "csignal",
    "cstdarg", "cstddef", "cstdint", "cstdio", "cstdlib", "cstring",
    "ctime", "cwchar", "cwctype", "deque", "exception", "execution",
    "filesystem", "forward_list", "fstream", "functional", "future",
    "initializer_list", "iomanip", "ios", "iosfwd", "iostream", "istream",
    "iterator", "limits", "list", "locale", "map", "memory", "mutex",
    "new", "numeric", "optional", "ostream", "queue", "random",
    "ratio", "regex", "scoped_allocator", "set", "shared_mutex",
    "source_location", "span", "sstream", "stack", "stdexcept", "streambuf",
    "string", "string_view", "strstream", "syncstream", "system_error",
    "thread", "tuple", "type_traits", "typeindex", "typeinfo",
    "unordered_map", "unordered_set", "utility", "valarray", "variant",
    "vector", "version", "bits/stdc++.h"
}


def _normalized_path(value):
    if not isinstance(value, str):
        return ""
    return value.replace("\\", "/")


def _source_records(project_files):
    records = []
    for item in project_files if isinstance(project_files, list) else []:
        if not isinstance(item, dict):
            continue
        path = _normalized_path(item.get("path"))
        content = item.get("content")
        language = SOURCE_LANGUAGES.get(
            PurePosixPath(path).suffix.lower()
        )
        if path and language and isinstance(content, str):
            records.append({
                "path": path,
                "content": content,
                "language": language
            })
    return records


def _manifest_dependencies(project_files):
    dependencies = {
        "Python": set(),
        "Rust": set(),
        "Java": set(),
        "C++": set()
    }

    for item in project_files if isinstance(project_files, list) else []:
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        content = item.get("content")
        if not isinstance(path, str) or not isinstance(content, str):
            continue

        filename = PurePosixPath(path.replace("\\", "/")).name
        if filename not in MANIFEST_NAMES:
            continue

        parsed = analyze_manifest(path, content)
        if filename in {"requirements.txt", "pyproject.toml"}:
            language = "Python"
        elif filename == "Cargo.toml":
            language = "Rust"
        else:
            language = "Java"

        for dependency in parsed:
            if isinstance(dependency, str) and dependency.strip():
                dependencies[language].add(
                    dependency.strip().split(":")[-1].lower().replace("-", "_")
                )
                dependencies[language].add(
                    dependency.strip().lower().replace("-", "_")
                )
    return dependencies


def _python_module_index(records):
    modules = set()
    for item in records:
        if item["language"] != "Python":
            continue
        path = PurePosixPath(item["path"])
        parts = list(path.with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts.pop()
        parts = [part for part in parts if part.isidentifier()]
        for index in range(len(parts)):
            modules.add(".".join(parts[index:]))
    return modules


def _java_package_index(records):
    packages = set()
    for item in records:
        if item["language"] != "Java":
            continue
        match = re.search(
            r"^\s*package\s+([\w.]+)\s*;",
            item["content"],
            re.MULTILINE
        )
        if match:
            packages.add(match.group(1))
    return packages


def _rust_module_index(records):
    modules = set()
    for item in records:
        if item["language"] != "Rust":
            continue
        path = PurePosixPath(item["path"])
        if path.stem not in {"lib", "main", "mod"}:
            modules.add(path.stem)
        modules.update(
            re.findall(r"\bmod\s+([A-Za-z_]\w*)\s*(?:;|\{)", item["content"])
        )
    return modules


def _append(records, item, import_name, kind, status, message):
    records.append({
        "file": item["path"],
        "language": item["language"],
        "import": import_name,
        "kind": kind,
        "status": status,
        "message": message
    })


def _python_imports(item, modules, declared, results, warnings):
    try:
        tree = ast.parse(item["content"], filename=item["path"])
    except SyntaxError as error:
        warnings.append({
            "file": item["path"],
            "message": f"Could not parse Python imports: {error.msg}."
        })
        return

    parent = list(PurePosixPath(item["path"]).parent.parts)
    if parent and all(part.isidentifier() for part in parent):
        current_package = ".".join(parent)
    else:
        current_package = ""

    for node in ast.walk(tree):
        imports = []
        if isinstance(node, ast.Import):
            imports.extend((alias.name, "absolute") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package_parts = current_package.split(".") if current_package else []
                trim = max(node.level - 1, 0)
                base = package_parts[:max(0, len(package_parts) - trim)]
                if node.module:
                    base.extend(node.module.split("."))
                    imports.append((
                        ".".join(part for part in base if part),
                        "relative"
                    ))
                else:
                    for alias in node.names:
                        target = ".".join(
                            part for part in base + [alias.name] if part
                        )
                        imports.append((target, "relative"))
            elif node.module:
                imports.append((node.module, "absolute"))

        for name, kind in imports:
            if not name:
                continue
            root = name.split(".")[0]
            if name in modules or root in modules:
                _append(
                    results, item, name, kind, "project_internal",
                    "Matching project source module found."
                )
            elif kind == "relative":
                _append(
                    results, item, name, kind, "confirmed_missing",
                    "Explicit relative import has no matching module in the reconstructed project."
                )
            elif root in sys.stdlib_module_names:
                _append(
                    results, item, name, kind, "standard_library",
                    "Recognized Python standard-library module."
                )
            elif root.replace("-", "_").lower() in declared:
                _append(
                    results, item, name, kind, "third_party",
                    "Dependency is declared by a project manifest."
                )
            else:
                _append(
                    results, item, name, kind, "unresolved",
                    "Not found in project sources or recognized dependencies; it may be an external dependency."
                )


def _rust_imports(item, modules, declared, results):
    content = item["content"]
    patterns = (
        (r"\buse\s+([A-Za-z_]\w*(?:::[A-Za-z_]\w*)*)", "use"),
        (r"\bextern\s+crate\s+([A-Za-z_]\w*)", "extern crate")
    )
    imports = []
    for pattern, kind in patterns:
        imports.extend(
            (match.group(1), kind)
            for match in re.finditer(pattern, content)
        )

    for name, kind in imports:
        root = name.split("::")[0]
        if root in {"std", "core", "alloc"}:
            status, message = "standard_library", "Recognized Rust standard library crate."
        elif root in {"crate", "self", "super"}:
            target_parts = name.split("::")[1:]
            target = target_parts[0] if target_parts else ""
            if target and target not in modules:
                status = "confirmed_missing"
                message = "Project-qualified module has no matching source module in the reconstructed project."
            else:
                status = "project_internal"
                message = "Project-qualified module reference."
        elif root.lower().replace("-", "_") in declared:
            status, message = "third_party", "Crate is declared by Cargo.toml."
        else:
            status, message = "unresolved", (
                "Crate is not found in project sources or Cargo.toml; "
                "it may be provided by the toolchain or an external dependency."
            )
        _append(results, item, name, kind, status, message)


def _java_imports(item, packages, declared, results):
    imports = re.findall(
        r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;",
        item["content"],
        re.MULTILINE
    )

    for name in imports:
        root = name.split(".")[0]
        if root in {"java", "javax", "jdk", "sun"}:
            status, message = "standard_library", "Recognized Java platform namespace."
        elif any(name == package or name.startswith(package + ".") for package in packages):
            status, message = "project_internal", "Matching project package found."
        elif root.lower().replace("-", "_") in declared:
            status, message = "third_party", "Dependency is declared by a project manifest."
        else:
            status, message = "unresolved", (
                "Import is not matched to a project package or declared dependency; "
                "it may be an external dependency."
            )
        _append(results, item, name, "import", status, message)


def _cpp_imports(item, project_files, results):
    project_paths = {
        _normalized_path(file.get("path"))
        for file in project_files if isinstance(file, dict)
    }
    parent = PurePosixPath(item["path"]).parent
    pattern = r"^\s*#\s*include\s*([<\"])([^>\"]+)[>\"]"
    for match in re.finditer(pattern, item["content"], re.MULTILINE):
        delimiter, header = match.groups()
        if delimiter == "<":
            first_part = header.split("/")[0]
            if header in CPP_STANDARD_HEADERS or first_part in CPP_STANDARD_HEADERS:
                status, message = "standard_library", "Recognized C++ standard or common implementation header."
            else:
                status, message = "third_party", (
                    "Angle-bracket include is treated as a toolchain or external header; "
                    "availability is not checked."
                )
        else:
            candidates = {
                (parent / header).as_posix(),
                header.replace("\\", "/")
            }
            if candidates.intersection(project_paths):
                status, message = "project_internal", "Matching quoted header found in project files."
            else:
                status, message = "unresolved", (
                    "Quoted include has no matching project file; compiler include search paths may still resolve it."
                )
        _append(results, item, header, "include", status, message)


def analyze_imports(project_files):
    """Classify source imports without executing or compiling project code."""
    records = _source_records(project_files)
    declared = _manifest_dependencies(project_files)
    python_modules = _python_module_index(records)
    java_packages = _java_package_index(records)
    rust_modules = _rust_module_index(records)
    imports = []
    warnings = []
    if not isinstance(project_files, list):
        warnings.append({
            "file": "",
            "message": "Project files must be provided as a list."
        })

    for item in records:
        language = item["language"]
        if language == "Python":
            _python_imports(
                item, python_modules, declared["Python"], imports, warnings
            )
        elif language == "Rust":
            _rust_imports(item, rust_modules, declared["Rust"], imports)
        elif language == "Java":
            _java_imports(item, java_packages, declared["Java"], imports)
        else:
            _cpp_imports(item, project_files, imports)

    counts = {
        "total": len(imports),
        "project_internal": 0,
        "standard_library": 0,
        "third_party": 0,
        "unresolved": 0,
        "confirmed_missing": 0
    }
    for item in imports:
        if item["status"] in counts:
            counts[item["status"]] += 1

    return {
        "summary": counts,
        "imports": imports,
        "warnings": warnings,
        "limitations": [
            "Import classification is static and does not resolve compiler or runtime search paths.",
            "Unresolved imports are not asserted to be missing."
        ]
    }
