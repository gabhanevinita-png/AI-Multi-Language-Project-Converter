import ast
import re
from pathlib import PurePosixPath

from converter.code_conversion_engine import convert_project_file
from converter.conversion_report import generate_conversion_report
from converter.dependency_analyzer import analyze_project_dependencies
from converter.dependency_mapper import map_dependencies
from converter.project_converter import prepare_project_conversion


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


def _safe_path(value):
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


def extract_project_structure(project_files):
    inventory = []
    classes = []
    functions = []

    for item in project_files if isinstance(project_files, list) else []:
        if not isinstance(item, dict):
            continue
        path = _safe_path(item.get("path"))
        content = item.get("content")
        if not path:
            continue
        suffix = PurePosixPath(path).suffix.lower()
        language = SOURCE_EXTENSIONS.get(suffix, "Other")
        inventory.append({
            "path": path,
            "language": language,
            "extension": suffix,
            "is_readable": isinstance(content, str)
        })

        if not isinstance(content, str):
            continue

        if language == "Python":
            try:
                tree = ast.parse(content, filename=path)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    classes.append({
                        "name": node.name,
                        "file": path,
                        "kind": "class"
                    })
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    functions.append({
                        "name": node.name,
                        "file": path,
                        "kind": "async_function" if isinstance(
                            node, ast.AsyncFunctionDef
                        ) else "function"
                    })
        elif language == "Rust":
            for name in re.findall(
                r"\b(?:pub\s+)?(?:fn|async\s+fn)\s+([A-Za-z_]\w*)",
                content
            ):
                functions.append({"name": name, "file": path, "kind": "function"})
            for name in re.findall(
                r"\b(?:pub\s+)?(?:struct|enum|trait)\s+([A-Za-z_]\w*)",
                content
            ):
                classes.append({"name": name, "file": path, "kind": "type"})
        elif language == "Java":
            for name in re.findall(
                r"\b(?:class|interface|enum|record)\s+([A-Za-z_$][\w$]*)",
                content
            ):
                classes.append({"name": name, "file": path, "kind": "type"})
            for name in re.findall(
                r"\b(?:public|private|protected|static|\s)+(?:[\w<>\[\].,$]+\s+)"
                r"([A-Za-z_$][\w$]*)\s*\([^;{}]*\)\s*(?:throws[^{}]+)?\{",
                content
            ):
                functions.append({"name": name, "file": path, "kind": "method"})
        elif language == "C++":
            for name in re.findall(
                r"\b(?:class|struct|enum\s+class)\s+([A-Za-z_]\w*)",
                content
            ):
                classes.append({"name": name, "file": path, "kind": "type"})
            for name in re.findall(
                r"(?:^|\n)\s*(?:[\w:*&<>,]+\s+)+"
                r"([A-Za-z_]\w*)\s*\([^;{}]*\)\s*(?:const\s*)?(?:\{|;)",
                content
            ):
                functions.append({"name": name, "file": path, "kind": "function"})

    return {
        "inventory": inventory,
        "classes": classes,
        "functions": functions,
        "summary": {
            "total_files": len(inventory),
            "source_files": sum(
                item["language"] != "Other" for item in inventory
            ),
            "classes": len(classes),
            "functions": len(functions)
        }
    }


def build_dependency_graph(project_files, source_language="Python"):
    files_by_module = {}
    files_by_stem = {}
    path_by_normalized = {}

    for item in project_files if isinstance(project_files, list) else []:
        if not isinstance(item, dict):
            continue
        path = _safe_path(item.get("path"))
        content = item.get("content")
        if not path or not isinstance(content, str):
            continue
        parsed_path = PurePosixPath(path)
        if SOURCE_EXTENSIONS.get(parsed_path.suffix.lower()) != source_language:
            continue

        path_by_normalized[path.casefold()] = path
        stem = parsed_path.stem
        files_by_stem.setdefault(stem.casefold(), set()).add(path)

        without_suffix = parsed_path.with_suffix("")
        parts = list(without_suffix.parts)
        if parts and parts[-1].casefold() == "__init__":
            parts.pop()
        module_name = ".".join(
            part for part in parts
            if part not
            in {"", "."}
        )
        if module_name:
            files_by_module[module_name.casefold()] = path

    graph = {
        path: set()
        for path in path_by_normalized.values()
    }
    internal_imports = []

    for item in project_files if isinstance(project_files, list) else []:
        if not isinstance(item, dict):
            continue
        path = _safe_path(item.get("path"))
        content = item.get("content")
        if not path or not isinstance(content, str):
            continue
        parsed_path = PurePosixPath(path)
        if SOURCE_EXTENSIONS.get(parsed_path.suffix.lower()) != source_language:
            continue

        names = []
        if source_language == "Python":
            try:
                tree = ast.parse(content, filename=path)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        current_parts = list(parsed_path.parent.parts)
                        trim = max(node.level - 1, 0)
                        if trim:
                            current_parts = current_parts[:-trim]
                        if node.module:
                            current_parts.extend(node.module.split("."))
                        names.append(".".join(
                            part for part in current_parts if part
                        ))
                    elif node.module:
                        names.append(node.module)
        elif source_language == "Rust":
            names.extend(re.findall(
                r"\b(?:mod|use)\s+([A-Za-z_]\w*(?:::[A-Za-z_]\w*)*)",
                content
            ))
        elif source_language == "Java":
            names.extend(re.findall(
                r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;",
                content,
                re.MULTILINE
            ))
        elif source_language == "C++":
            names.extend(re.findall(
                r"^\s*#\s*include\s*[<\"]([^>\"]+)[>\"]",
                content,
                re.MULTILINE
            ))

        for name in names:
                root = name.split(".")[0]
                target = files_by_module.get(name.casefold())
                if target is None:
                    target = files_by_module.get(root.casefold())
                if target is None:
                    matches = files_by_stem.get(root.casefold(), set())
                    target = next(iter(matches), None) if len(matches) == 1 else None

                if target and target != path:
                    graph.setdefault(path, set()).add(target)
                    internal_imports.append({
                        "source": path,
                        "target": target,
                        "import": name
                    })

    circular = find_circular_dependencies(graph)
    conversion_order = determine_conversion_order(graph)

    return {
        "graph": graph,
        "internal_imports": internal_imports,
        "circular_dependencies": circular,
        "conversion_order": conversion_order
    }


def find_circular_dependencies(graph):
    index = 0
    indexes = {}
    lowlinks = {}
    stack = []
    on_stack = set()
    components = []

    def visit(node):
        nonlocal index
        indexes[node] = index
        lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)

        for target in sorted(graph.get(node, set())):
            if target not in indexes:
                visit(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in on_stack:
                lowlinks[node] = min(lowlinks[node], indexes[target])

        if lowlinks[node] == indexes[node]:
            component = []
            while stack:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1 or (
                len(component) == 1
                and component[0] in graph.get(component[0], set())
            ):
                components.append(sorted(component))

    for node in sorted(graph):
        if node not in indexes:
            visit(node)

    return components


def determine_conversion_order(graph):
    visiting = set()
    visited = set()
    order = []

    def visit(node):
        if node in visited:
            return
        if node in visiting:
            return
        visiting.add(node)
        for dependency in sorted(graph.get(node, set())):
            visit(dependency)
        visiting.remove(node)
        visited.add(node)
        order.append(node)

    for node in sorted(graph):
        visit(node)

    return order


def rust_target_path(original_path):
    safe_path = _safe_path(original_path)
    if not safe_path:
        return None
    parsed = PurePosixPath(safe_path)
    parts = list(parsed.parent.parts)
    if parts == ["src"]:
        relative = parsed.stem
    elif parsed.parent == PurePosixPath("."):
        relative = parsed.stem
    else:
        cleaned = [
            part for part in parts
            if part not in {"", "."}
        ]
        relative = "/".join(cleaned + [parsed.stem])
    return f"src/{relative}.rs"


def target_project_path(original_path, source_language, target_language):
    """Create a safe conventional target path for any supported language pair."""
    safe_path = _safe_path(original_path)
    if not safe_path:
        return None

    parsed = PurePosixPath(safe_path)
    stem = parsed.stem
    parent = parsed.parent

    if target_language == "Rust":
        if source_language == "Python":
            if parent == PurePosixPath("."):
                relative = stem
            elif parent == PurePosixPath("src"):
                relative = stem
            else:
                relative = "/".join(
                    [part for part in parent.parts if part not in {"", "."}]
                    + [stem]
                )
            return f"src/{relative}.rs"
        return f"src/{stem}.rs"

    if target_language == "Python":
        if parent == PurePosixPath("."):
            relative = stem
        else:
            relative = "/".join(
                [part for part in parent.parts if part not in {"", "."}]
                + [stem]
            )
        return f"{relative}.py"

    if target_language == "Java":
        relative = "/".join(
            [part for part in parent.parts if part not in {
                "", ".", "src", "main", "java", "source", "include"
            }] + [stem]
        )
        return f"src/main/java/{relative}.java"

    if target_language == "C++":
        relative = "/".join(
            [part for part in parent.parts if part not in {
                "", ".", "src", "include"
            }] + [stem]
        )
        return f"src/{relative}.cpp"

    return safe_path


def prepare_coordinated_jobs(project_files, source_language, target_language):
    prepared = prepare_project_conversion(
        project_files,
        source_language,
        target_language
    )
    graph_report = build_dependency_graph(project_files, source_language)

    if source_language != target_language:
        existing_targets = {
            str(file.get("path", "")).replace("\\", "/").casefold()
            for file in project_files
            if isinstance(file, dict) and file.get("path")
        }
        assigned_targets = set()
        for job in prepared:
            original = job.get("original_path")
            if job.get("status") == "Ready for conversion":
                target = target_project_path(
                    original,
                    source_language,
                    target_language
                )
                if target:
                    target_key = target.casefold()
                    if (
                        target_key in existing_targets
                        or target_key in assigned_targets
                    ):
                        job["status"] = "Skipped: duplicate target path"
                    else:
                        assigned_targets.add(target_key)
                        job["target_path"] = target
                        job["original_target_path"] = target

    return prepared, graph_report


def sanitize_rust_crate_name(value):
    name = re.sub(r"[^A-Za-z0-9_]", "_", str(value).lower())
    name = re.sub(r"_+", "_", name).strip("_")
    if not name:
        name = "converted_python_project"
    if name[0].isdigit():
        name = "_" + name
    return name


def generate_rust_cargo_manifest(
    project_name,
    dependencies=None,
    mapping_results=None
):
    crate_name = sanitize_rust_crate_name(project_name)
    unmapped = []
    mapped = []

    for item in mapping_results if isinstance(mapping_results, list) else []:
        if not isinstance(item, dict):
            continue
        target = item.get("target_dependency")
        status = str(item.get("status", "")).casefold()
        if "equivalent candidate" in status and target:
            mapped.append((item.get("source_dependency"), target))
        else:
            unmapped.append((
                item.get("source_dependency"),
                item.get("target_dependency")
            ))

    if dependencies:
        known = {
            str(item.get("dependency"))
            for item in dependencies if isinstance(item, dict)
        }
        for item in unmapped:
            if item[0] not in known:
                continue

    lines = [
        "[package]",
        f'name = "{crate_name}"',
        'version = "0.1.0"',
        'edition = "2021"',
        "",
        "[dependencies]",
        "# Dependency replacement versions are intentionally omitted.",
        "# Cargo.toml remains syntactically valid until versions are reviewed."
    ]

    candidates = []
    seen = set()
    for source, target in mapped:
        key = str(target).strip().lower()
        if not key or key in seen:
            continue
        if re.fullmatch(r"[A-Za-z0-9_-]+", key):
            seen.add(key)
            candidates.append((source, key))

    for source, target in candidates:
        lines.append(
            f'# MANUAL REVIEW: {source} -> {target} (version required)'
        )
    for source, target in unmapped:
        if source:
            lines.append(
                f'# MANUAL REVIEW: {source} -> '
                f'{target or "no mapped candidate"}'
            )

    return "\n".join(lines).rstrip() + "\n"


def generate_java_maven_config(project_name):
    artifact = sanitize_rust_crate_name(project_name)
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<project xmlns=\"http://maven.apache.org/POM/4.0.0\">\n"
        "  <modelVersion>4.0.0</modelVersion>\n"
        f"  <groupId>converted.project</groupId>\n"
        f"  <artifactId>{artifact}</artifactId>\n"
        "  <version>1.0-SNAPSHOT</version>\n"
        "  <properties>\n"
        "    <maven.compiler.release>17</maven.compiler.release>\n"
        "  </properties>\n"
        "</project>\n"
    )


def generate_cpp_cmake_config(project_name):
    name = sanitize_rust_crate_name(project_name)
    return (
        "cmake_minimum_required(VERSION 3.16)\n"
        f'project({name} LANGUAGES CXX)\n\n'
        "set(CMAKE_CXX_STANDARD 17)\n"
        "set(CMAKE_CXX_STANDARD_REQUIRED ON)\n\n"
        "file(GLOB_RECURSE PROJECT_SOURCES CONFIGURE_DEPENDS\n"
        "     src/*.cpp src/*.cc src/*.cxx)\n"
        "if(PROJECT_SOURCES)\n"
        "  add_library(converted_project ${PROJECT_SOURCES})\n"
        "  target_include_directories(converted_project PUBLIC include src)\n"
        "endif()\n"
    )


def generate_python_project_config(project_files, project_name):
    requirements = []
    for item in project_files if isinstance(project_files, list) else []:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path", "")).replace("\\", "/")
        content = item.get("content")
        if PurePosixPath(path).name == "requirements.txt" and isinstance(content, str):
            requirements.extend(
                line.strip() for line in content.splitlines()
                if line.strip() and not line.strip().startswith("#")
            )

    name = sanitize_rust_crate_name(project_name)
    pyproject = (
        "[build-system]\n"
        'requires = ["setuptools>=68"]\n'
        'build-backend = "setuptools.build_meta"\n\n'
        "[project]\n"
        f'name = "{name.replace("_", "-")}"\n'
        'version = "0.1.0"\n'
        'requires-python = ">=3.11"\n'
    )
    if requirements:
        pyproject += "dependencies = [\n"
        pyproject += "".join(
            f'    "{requirement.replace(chr(34), chr(39))}",\n'
            for requirement in requirements
        )
        pyproject += "]\n"

    return pyproject


def run_complete_project_conversion(
    project_files,
    source_language,
    target_language,
    enable_translation=False,
    converter=None,
    progress_callback=None
):
    if not isinstance(project_files, list):
        raise ValueError("Project files must be a list.")

    prepared, graph_report = prepare_coordinated_jobs(
        project_files,
        source_language,
        target_language
    )
    converter = converter or convert_project_file
    structure = extract_project_structure(project_files)
    dependencies = analyze_project_dependencies(project_files)
    mappings = map_dependencies(
        dependencies,
        source_language,
        target_language
    )

    converted_by_path = {}
    results = []
    total = len(prepared)
    for index, job in enumerate(prepared):
        if callable(progress_callback):
            progress_callback(
                index + 1,
                total,
                job.get("original_path", "unknown")
            )

        if job["status"] == "Ready for conversion":
            coordinated_context = []
            for related in job.get("related_files", []):
                path = related.get("path")
                content = related.get("content")
                converted = converted_by_path.get(
                    str(path).replace("\\", "/").casefold()
                ) if isinstance(path, str) else None
                if converted:
                    content = converted
                if isinstance(content, str) and content.strip():
                    coordinated_context.append({
                        "path": path,
                        "language": related.get("language"),
                        "content": content
                    })
            coordinated_job = dict(job)
            coordinated_job["coordinated_context"] = coordinated_context
            result = converter(
                coordinated_job,
                source_language,
                target_language,
                enable_translation
            )
        else:
            result = {
                "original_path": job["original_path"],
                "target_path": job["target_path"],
                "source_language": source_language,
                "target_language": target_language,
                "original_content": job.get("original_content", ""),
                "converted_content": None,
                "status": job["status"],
                "error": None,
                "project_context_used": False,
                "related_files_count": len(
                    job.get("related_files", [])
                )
            }

        result["original_content"] = job.get(
            "original_content",
            result.get("original_content", "")
        )
        result["related_files_count"] = len(
            job.get("related_files", [])
        )
        result["converted_dependencies"] = [
            path for path in graph_report["graph"].get(
                job.get("original_path"), set()
            )
            if converted_by_path.get(
                str(path).replace("\\", "/").casefold()
            )
        ]
        results.append(result)
        if result.get("status") == "Converted":
            original_key = str(result.get("original_path", "")).replace(
                "\\", "/"
            ).casefold()
            converted_by_path[original_key] = result.get("converted_content")

    report = generate_conversion_report(results)
    generated_files = []
    if source_language == "Python" and target_language == "Rust":
        cargo = generate_rust_cargo_manifest(
            "converted_python_project",
            dependencies,
            mappings
        )
        generated_files.append({
            "path": "Cargo.toml",
            "content": cargo,
            "kind": "generated_manifest"
        })
    elif target_language == "Java":
        generated_files.append({
            "path": "pom.xml",
            "content": generate_java_maven_config("converted_java_project"),
            "kind": "generated_manifest"
        })
    elif target_language == "C++":
        generated_files.append({
            "path": "CMakeLists.txt",
            "content": generate_cpp_cmake_config("converted_cpp_project"),
            "kind": "generated_manifest"
        })
    elif target_language == "Python":
        generated_files.append({
            "path": "pyproject.toml",
            "content": generate_python_project_config(
                project_files,
                "converted_python_project"
            ),
            "kind": "generated_manifest"
        })

    report["project_inventory"] = structure
    report["dependency_graph"] = {
        "internal_imports": graph_report["internal_imports"],
        "circular_dependencies": graph_report["circular_dependencies"],
        "conversion_order": graph_report["conversion_order"],
        "graph": {
            source: sorted(targets)
            for source, targets in graph_report["graph"].items()
        }
    }
    report["dependency_analysis"] = dependencies
    report["dependency_mapping"] = mappings
    report["generated_files"] = generated_files
    test_suggestions = []
    for function in structure["functions"]:
        test_suggestions.append({
            "kind": "function",
            "target": function["name"],
            "file": function["file"],
            "suggestion": (
                "Provide representative inputs and assert expected outputs "
                "and edge-case behavior."
            ),
            "verified": False,
            "verification_status": "Not executed"
        })
    for class_info in structure["classes"]:
        test_suggestions.append({
            "kind": "class_or_type",
            "target": class_info["name"],
            "file": class_info["file"],
            "suggestion": (
                "Exercise construction, public methods, state transitions "
                "and representative error conditions."
            ),
            "verified": False,
            "verification_status": "Not executed"
        })

    manual_review = [
        {
            "item": "Review generated public interfaces",
            "reason": "Static conversion may change signatures or types.",
            "required": True
        },
        {
            "item": "Review dependency replacements",
            "reason": "Candidate libraries are not guaranteed API-compatible.",
            "required": bool(mappings)
        },
        {
            "item": "Review circular module relationships",
            "reason": "Automatic conversion order cannot resolve all cycles.",
            "required": bool(graph_report["circular_dependencies"])
        },
        {
            "item": "Run an explicitly approved isolated build",
            "reason": "File-level checks do not prove whole-project compilation.",
            "required": True
        }
    ]

    converted_count = sum(
        1 for item in results
        if item.get("status") == "Converted"
    )
    confidence = round(
        (converted_count / total * 100) if total else 0,
        2
    )
    report["test_suggestions"] = test_suggestions
    report["behavioral_comparison"] = {
        "status": "Not executed",
        "executed": False,
        "message": (
            "No uploaded or converted program was executed automatically."
        )
    }
    report["manual_review_checklist"] = manual_review
    report["conversion_confidence"] = {
        "heuristic_score": confidence,
        "basis": "Converted-file percentage",
        "limitations": [
            "Does not measure behavioral equivalence.",
            "Does not prove whole-project compilation.",
            "Does not verify dependency compatibility."
        ]
    }

    return {
        "results": results,
        "report": report,
        "mapping_results": mappings,
        "generated_files": generated_files,
        "graph": graph_report,
        "structure": structure
    }
