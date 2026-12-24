
import ast
import re
import shutil
import subprocess
import tempfile

from pathlib import Path, PurePosixPath

from converter.project_validator import (
    validate_complete_project as _validate_complete_project
)


VALIDATION_TIMEOUT = 30
MAX_VALIDATION_SIZE = 200_000

COMPILER_COMMANDS = {
    "Rust": ["rustc"],
    "Java": ["javac"],
    "C++": ["g++"]
}


def check_python_syntax(code):

    try:
        ast.parse(code)

        return {
            "status": "Syntax valid",
            "message": "Python syntax check passed."
        }

    except SyntaxError as error:

        return {
            "status": "Syntax error",
            "message": f"Line {error.lineno}: {error.msg}"
        }


def check_compiler_availability(language):

    command = COMPILER_COMMANDS.get(language)

    if not command:
        return False

    return shutil.which(command[0]) is not None


def get_safe_java_filename(code, target_path=None):

    """
    Find the public Java type and use its required filename.
    Fall back to the generated target filename when possible.
    """

    public_type = re.search(
        r"\bpublic\s+(?:(?:abstract|final|sealed)\s+)?"
        r"(?:class|interface|enum|record)\s+([A-Za-z_$][\w$]*)",
        code
    )

    if public_type:
        return public_type.group(1) + ".java"

    if target_path:

        filename = PurePosixPath(
            str(target_path).replace("\\", "/")
        ).name

        if filename.endswith(".java") and filename != ".java":
            return filename

    return "Validation.java"


def validate_compiled_language(
    code,
    language,
    target_path=None
):

    compiler = COMPILER_COMMANDS.get(language)

    if not compiler:

        return {
            "status": "Unsupported",
            "message": "No validator available."
        }

    if not isinstance(code, str) or not code.strip():

        return {
            "status": "Invalid output",
            "message": "Source code is empty."
        }

    if len(code.encode("utf-8")) > MAX_VALIDATION_SIZE:

        return {
            "status": "Validation failed",
            "message": "Source code exceeds the validation size limit."
        }

    if not check_compiler_availability(language):

        return {
            "status": "Compiler unavailable",
            "message": f"{compiler[0]} was not found on this system."
        }

    with tempfile.TemporaryDirectory() as temp_dir:

        temp_path = Path(temp_dir)

        if language == "Java":

            filename = get_safe_java_filename(
                code,
                target_path
            )

        else:

            filename = {
                "Rust": "validation.rs",
                "C++": "validation.cpp"
            }[language]

        source_path = temp_path / filename

        output_path = temp_path / "validation_output"

        try:

            source_path.write_text(
                code,
                encoding="utf-8"
            )

            if language == "Rust":

                command = [
                    "rustc",
                    "--crate-type",
                    "lib",
                    "--emit=metadata",
                    str(source_path),
                    "-o",
                    str(output_path)
                ]

            elif language == "Java":

                command = [
                    "javac",
                    "-proc:none",
                    "-d",
                    str(temp_path),
                    str(source_path)
                ]

            else:

                command = [
                    "g++",
                    "-fsyntax-only",
                    str(source_path)
                ]

            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=VALIDATION_TIMEOUT,
                cwd=temp_dir,
                shell=False
            )

            if result.returncode == 0:

                return {
                    "status": "Compilation check passed",
                    "message": (
                        f"{language} validation completed successfully."
                    )
                }

            return {
                "status": "Compilation error",
                "message": (
                    result.stderr[:5000]
                    or "Compiler reported an error."
                )
            }

        except subprocess.TimeoutExpired:

            return {
                "status": "Validation timeout",
                "message": (
                    "Compiler exceeded the validation time limit."
                )
            }

        except Exception as error:

            return {
                "status": "Validation failed",
                "message": str(error)
            }


def validate_converted_file(result):

    code = result.get("converted_content")

    language = result.get("target_language")

    validation = {
        "validation_status": "Not validated",
        "validation_message": ""
    }

    if result.get("status") != "Converted":

        validation["validation_status"] = "Skipped"

        validation["validation_message"] = (
            "File was not successfully converted."
        )

        return validation

    if not isinstance(code, str) or not code.strip():

        validation["validation_status"] = "Invalid output"

        validation["validation_message"] = (
            "Converted code is empty."
        )

        return validation

    if language == "Python":

        check = check_python_syntax(code)

    elif language in COMPILER_COMMANDS:

        check = validate_compiled_language(
            code,
            language,
            result.get("target_path")
        )

    else:

        check = {
            "status": "Unsupported",
            "message": "Unsupported target language."
        }

    validation["validation_status"] = check["status"]

    validation["validation_message"] = check["message"]

    return validation


def validate_conversion_results(results):

    validated_results = []

    for result in results:

        if not isinstance(result, dict):
            continue

        updated_result = result.copy()

        validation = validate_converted_file(
            updated_result
        )

        updated_result.update(validation)

        validated_results.append(updated_result)

    return validated_results


def get_validation_summary(results):

    summary = {
        "total_files": len(results),
        "syntax_valid": 0,
        "compilation_passed": 0,
        "compilation_errors": 0,
        "compiler_unavailable": 0,
        "validation_failed": 0,
        "skipped": 0
    }

    for result in results:

        status = result.get(
            "validation_status",
            "Not validated"
        )

        if status == "Syntax valid":
            summary["syntax_valid"] += 1

        elif status == "Compilation check passed":
            summary["compilation_passed"] += 1

        elif status == "Compilation error":
            summary["compilation_errors"] += 1

        elif status == "Compiler unavailable":
            summary["compiler_unavailable"] += 1

        elif status in {
            "Validation failed",
            "Validation timeout",
            "Invalid output"
        }:
            summary["validation_failed"] += 1

        else:
            summary["skipped"] += 1

    return summary


def validate_complete_project(
    project_files,
    conversion_results,
    source_language=None,
    target_language=None,
    dependencies=None,
    mapping_results=None
):
    """Run consolidated static checks against the reconstructed project."""
    return _validate_complete_project(
        project_files,
        conversion_results,
        source_language=source_language,
        target_language=target_language,
        dependencies=dependencies,
        mapping_results=mapping_results
    )
