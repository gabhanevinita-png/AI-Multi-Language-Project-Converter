from converter.dependency_validator import validate_dependency_mappings
from converter.import_analyzer import analyze_imports
from converter.structure_validator import (
    validate_project_structure,
    validate_rust_project,
    validate_java_project,
    validate_cpp_project
)


def _path_key(value):
    if not isinstance(value, str):
        return ""
    return value.replace("\\", "/").casefold()


def _reconstruct_project(project_files, conversion_results):
    conversion_results = (
        conversion_results if isinstance(conversion_results, list) else []
    )
    converted_by_original = {}
    expected_source_paths = []

    for result in conversion_results:
        if not isinstance(result, dict) or result.get("status") != "Converted":
            continue
        original_path = _path_key(result.get("original_path"))
        target_path = result.get("target_path")
        if isinstance(target_path, str) and target_path:
            expected_source_paths.append(target_path)
        if original_path and original_path not in converted_by_original:
            converted_by_original[original_path] = result

    reconstructed = []
    matched_originals = set()
    for file_info in project_files if isinstance(project_files, list) else []:
        if not isinstance(file_info, dict):
            reconstructed.append(file_info)
            continue
        original_path = file_info.get("path")
        key = _path_key(original_path)
        conversion = converted_by_original.get(key)
        if conversion is None:
            reconstructed.append({
                "path": original_path,
                "content": file_info.get("content")
            })
            continue

        matched_originals.add(key)
        reconstructed.append({
            "path": conversion.get("target_path", original_path),
            "content": conversion.get("converted_content")
        })

    for original_key, conversion in converted_by_original.items():
        if original_key in matched_originals:
            continue
        reconstructed.append({
            "path": conversion.get("target_path"),
            "content": conversion.get("converted_content")
        })

    return reconstructed, expected_source_paths


def validate_complete_project(
    project_files,
    conversion_results,
    source_language=None,
    target_language=None,
    dependencies=None,
    mapping_results=None
):
    """Reconstruct converted outputs and run consolidated static project checks."""
    input_errors = []
    if not isinstance(project_files, list):
        input_errors.append({
            "code": "invalid_project_files",
            "message": "Project files must be provided as a list."
        })
        project_files = []
    if conversion_results is None:
        conversion_results = []
    elif not isinstance(conversion_results, list):
        input_errors.append({
            "code": "invalid_conversion_results",
            "message": "Conversion results must be provided as a list."
        })
        conversion_results = []

    reconstructed, expected_source_paths = _reconstruct_project(
        project_files,
        conversion_results
    )

    if target_language == "Rust":
        has_cargo = any(
            isinstance(item, dict)
            and str(item.get("path", "")).replace("\\", "/").casefold()
            == "cargo.toml"
            for item in reconstructed
        )
        if not has_cargo:
            reconstructed.append({
                "path": "Cargo.toml",
                "content": (
                    '[package]\n'
                    'name = "converted_python_project"\n'
                    'version = "0.1.0"\n'
                    'edition = "2021"\n\n'
                    '[dependencies]\n'
                )
            })
    elif target_language == "Java":
        if not any(
            isinstance(item, dict)
            and str(item.get("path", "")).replace("\\", "/").casefold()
            == "pom.xml"
            for item in reconstructed
        ):
            reconstructed.append({
                "path": "pom.xml",
                "content": (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<project xmlns="http://maven.apache.org/POM/4.0.0">\n'
                    '  <modelVersion>4.0.0</modelVersion>\n'
                    '  <groupId>converted.project</groupId>\n'
                    '  <artifactId>converted-java-project</artifactId>\n'
                    '  <version>1.0-SNAPSHOT</version>\n'
                    '</project>\n'
                )
            })
    elif target_language == "C++":
        if not any(
            isinstance(item, dict)
            and str(item.get("path", "")).replace("\\", "/").casefold()
            == "cmakelists.txt"
            for item in reconstructed
        ):
            reconstructed.append({
                "path": "CMakeLists.txt",
                "content": (
                    "cmake_minimum_required(VERSION 3.16)\n"
                    "project(converted_cpp_project LANGUAGES CXX)\n"
                    "set(CMAKE_CXX_STANDARD 17)\n"
                )
            })

    structure_report = validate_project_structure(
        reconstructed,
        expected_source_paths
    )
    rust_report = (
        validate_rust_project(reconstructed)
        if target_language == "Rust"
        else None
    )
    java_report = (
        validate_java_project(reconstructed)
        if target_language == "Java"
        else None
    )
    cpp_report = (
        validate_cpp_project(reconstructed)
        if target_language == "C++"
        else None
    )
    import_report = analyze_imports(reconstructed)
    dependency_report = validate_dependency_mappings(
        mapping_results,
        dependencies
    )

    errors = input_errors + [
        issue for issue in structure_report["errors"]
    ]
    if rust_report:
        errors.extend(rust_report["errors"])
    if java_report:
        errors.extend(java_report["errors"])
    if cpp_report:
        errors.extend(cpp_report["errors"])
    confirmed_missing = [
        item for item in import_report["imports"]
        if item["status"] == "confirmed_missing"
    ]
    for item in confirmed_missing:
        errors.append({
            "code": "confirmed_missing_import",
            "path": item["file"],
            "message": (
                f"Project-local import {item['import']!r} has no matching "
                "project module."
            )
        })

    warnings = [
        issue for issue in structure_report["warnings"]
    ]
    if rust_report:
        warnings.extend(rust_report["warnings"])
    if java_report:
        warnings.extend(java_report["warnings"])
    if cpp_report:
        warnings.extend(cpp_report["warnings"])
    warnings.extend(import_report["warnings"])
    warnings.extend(
        {"code": "dependency_review", "message": item["message"],
         "dependency": item["source_dependency"], "path": item["source_file"]}
        for item in dependency_report["manual_reviewable"]
    )

    status = (
        "issues_found" if errors
        else "passed_with_warnings" if warnings
        else "passed"
    )
    return {
        "status": status,
        "languages": {
            "source": source_language,
            "target": target_language
        },
        "summary": {
            "status": status,
            "files_checked": len(reconstructed),
            "structural_errors": (
                len(structure_report["errors"])
                + len(input_errors)
                + (
                    len(rust_report["errors"])
                    if rust_report else 0
                )
                + (
                    len(java_report["errors"])
                    if java_report else 0
                )
                + (
                    len(cpp_report["errors"])
                    if cpp_report else 0
                )
            ),
            "errors": len(errors),
            "warnings": len(warnings),
            "imports": import_report["summary"],
            "dependencies": dependency_report["summary"]
        },
        "structure": structure_report,
        "rust": rust_report,
        "java": java_report,
        "cpp": cpp_report,
        "imports": import_report,
        "dependencies": dependency_report,
        "errors": errors,
        "warnings": warnings,
        "limitations": [
            "File-level syntax or compiler checks do not constitute whole-project compilation.",
            "These static checks do not establish behavioral correctness.",
            "Unresolved imports are not asserted to be missing."
        ]
    }
