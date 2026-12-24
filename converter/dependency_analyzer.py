
import ast
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath


PYTHON_BUILTINS = {
    "os", "sys", "math", "json", "re", "time",
    "random", "pathlib", "typing", "collections",
    "datetime", "subprocess", "sqlite3", "csv",
    "statistics", "logging", "unittest"
}


def analyze_python(content):
    dependencies = set()

    try:
        tree = ast.parse(content)

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for item in node.names:
                    dependencies.add(item.name.split(".")[0])

            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    dependencies.add(node.module.split(".")[0])

    except SyntaxError:
        return []

    return sorted(
        dep for dep in dependencies
        if dep not in PYTHON_BUILTINS
    )


def analyze_rust(content):
    dependencies = set()

    pattern = r"^\s*(?:pub\s+)?use\s+([a-zA-Z_][a-zA-Z0-9_]*)"

    for match in re.findall(pattern, content, re.MULTILINE):
        if match not in {"std", "core", "self", "super"}:
            dependencies.add(match)

    return sorted(dependencies)


def analyze_java(content):
    dependencies = set()

    pattern = r"^\s*import\s+(?:static\s+)?([\w.]+)"

    for match in re.findall(pattern, content, re.MULTILINE):
        parts = match.split(".")

        if parts[0] not in {"java", "javax", "jdk"}:
            dependencies.add(match)

    return sorted(dependencies)


def analyze_cpp(content):
    dependencies = set()

    pattern = r"#include\s*[<\"]([^>\"]+)[>\"]"

    for match in re.findall(pattern, content):
        if not match.startswith(("iostream", "string", "vector",
                                 "map", "set", "algorithm",
                                 "fstream", "cmath", "memory")):
            dependencies.add(match)

    return sorted(dependencies)


def analyze_manifest(path, content):
    name = PurePosixPath(path).name

    try:
        if name == "requirements.txt":
            return [
                line.split("==")[0].split(">=")[0].strip()
                for line in content.splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]

        if name == "Cargo.toml":
            data = tomllib.loads(content)
            return list(data.get("dependencies", {}).keys())

        if name == "pyproject.toml":
            data = tomllib.loads(content)
            dependencies = data.get("project", {}).get(
                "dependencies", []
            )
            return [
                re.split(r"[<>=!~;\[]", dep)[0].strip()
                for dep in dependencies
            ]

        if name == "pom.xml":
            root = ET.fromstring(content)
            namespace = ""

            if root.tag.startswith("{"):
                namespace = root.tag.split("}")[0] + "}"

            result = []

            for dependency in root.findall(
                f".//{namespace}dependency"
            ):
                group = dependency.find(f"{namespace}groupId")
                artifact = dependency.find(f"{namespace}artifactId")

                if group is not None and artifact is not None:
                    result.append(
                        f"{group.text}:{artifact.text}"
                    )

            return result

    except Exception:
        return []

    return []


def analyze_project_dependencies(project_files):

    results = []

    for file in project_files:

        content = file.get("content")

        if content is None:
            continue

        path = file["path"]
        extension = PurePosixPath(path).suffix.lower()
        filename = PurePosixPath(path).name

        if filename in {
            "requirements.txt",
            "Cargo.toml",
            "pyproject.toml",
            "pom.xml"
        }:
            dependencies = analyze_manifest(path, content)
            method = "Manifest"

        elif extension == ".py":
            dependencies = analyze_python(content)
            method = "Python imports"

        elif extension == ".rs":
            dependencies = analyze_rust(content)
            method = "Rust use statements"

        elif extension == ".java":
            dependencies = analyze_java(content)
            method = "Java imports"

        elif extension in {".cpp", ".cc", ".cxx", ".h", ".hpp"}:
            dependencies = analyze_cpp(content)
            method = "C++ includes"

        else:
            continue

        for dependency in dependencies:
            results.append({
                "file": path,
                "dependency": dependency,
                "detected_by": method
            })

    return results
