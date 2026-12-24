
import io
import json
import zipfile

from pathlib import PurePosixPath


def normalize_safe_path(file_path):
    """Normalize and validate a project-relative file path."""

    if not isinstance(file_path, str) or not file_path.strip():
        return None

    normalized = file_path.replace("\\", "/")

    path = PurePosixPath(normalized)

    if (
        path.is_absolute()
        or ".." in path.parts
        or "\x00" in normalized
        or (path.parts and path.parts[0].endswith(":"))
    ):
        return None

    if not path.parts:
        return None

    return path.as_posix()


def _available_generated_path(filename, included_files):
    preferred = normalize_safe_path(filename)
    if not preferred:
        raise ValueError(f"Invalid generated archive path: {filename}")
    if preferred.casefold() not in included_files:
        return preferred

    path = PurePosixPath(filename)
    index = 1
    while True:
        suffix = "" if index == 1 else f"_{index}"
        candidate = normalize_safe_path(
            str(PurePosixPath("converter_reports") / (
                f"{path.stem}{suffix}{path.suffix}"
            ))
        )
        if candidate and candidate.casefold() not in included_files:
            return candidate
        index += 1


def prepare_report(conversion_report):
    """
    Create a lightweight report containing conversion,
    quality and validation information without source code.
    """

    content_keys = {
        "content",
        "original_content",
        "converted_content",
        "raw_content",
        "source_code"
    }

    def remove_source_content(value):
        if isinstance(value, dict):
            return {
                key: remove_source_content(item)
                for key, item in value.items()
                if key not in content_keys
            }
        if isinstance(value, list):
            return [remove_source_content(item) for item in value]
        if isinstance(value, tuple):
            return [remove_source_content(item) for item in value]
        return value

    report = remove_source_content(conversion_report)
    report["files"] = report.get("files", [])

    report["report_information"] = {
        "contains_source_code": False,
        "contains_quality_metrics": True,
        "contains_validation_results": True
    }

    return report


def generate_project_zip(
    original_files,
    conversion_results,
    conversion_report
):
    """
    Reconstruct a project ZIP while preserving its
    directory structure.

    Successfully converted files replace their originals.
    Other readable files are preserved.

    The ZIP also includes quality and validation reports.
    """

    if not isinstance(original_files, list):
        raise ValueError(
            "Original files must be a list."
        )

    if not isinstance(conversion_results, list):
        raise ValueError(
            "Conversion results must be a list."
        )

    if not isinstance(conversion_report, dict):
        raise ValueError(
            "Conversion report must be a dictionary."
        )

    # --------------------------------------------------
    # INDEX SUCCESSFULLY CONVERTED FILES
    # --------------------------------------------------

    converted_by_path = {}

    for result in conversion_results:

        if not isinstance(result, dict):
            continue

        if result.get("status") != "Converted":
            continue

        converted_content = result.get(
            "converted_content"
        )

        if converted_content is None:
            continue

        original_path = normalize_safe_path(
            result.get("original_path")
        )

        target_path = normalize_safe_path(
            result.get("target_path")
        )

        if not original_path or not target_path:
            continue

        if original_path in converted_by_path:
            raise ValueError(
                f"Duplicate conversion result: {original_path}"
            )

        converted_by_path[original_path] = {
            "target_path": target_path,
            "converted_content": converted_content
        }

    # --------------------------------------------------
    # CREATE ZIP ARCHIVE
    # --------------------------------------------------

    output = io.BytesIO()

    included_files = set()

    with zipfile.ZipFile(
        output,
        mode="w",
        compression=zipfile.ZIP_DEFLATED
    ) as archive:

        # ----------------------------------------------
        # ADD PROJECT FILES
        # ----------------------------------------------

        for file_info in original_files:

            if not isinstance(file_info, dict):
                continue

            original_path = normalize_safe_path(
                file_info.get("path")
            )

            original_content = file_info.get("content")

            if not original_path:
                continue

            converted = converted_by_path.get(
                original_path
            )

            if converted:

                archive_path = converted["target_path"]

                content = converted["converted_content"]

            else:

                if original_content is not None:
                    content = original_content
                    archive_path = original_path
                elif isinstance(file_info.get("raw_content"), bytes):
                    content = file_info["raw_content"]
                    archive_path = original_path
                else:
                    continue

            # ------------------------------------------
            # CHECK OUTPUT PATH
            # ------------------------------------------

            safe_archive_path = normalize_safe_path(
                archive_path
            )

            if not safe_archive_path:
                continue

            if safe_archive_path.casefold() in included_files:

                raise ValueError(
                    f"Duplicate output path detected: "
                    f"{safe_archive_path}"
                )

            included_files.add(safe_archive_path.casefold())

            # ------------------------------------------
            # CONVERT CONTENT TO BYTES
            # ------------------------------------------

            if isinstance(content, str):

                content = content.encode("utf-8")

            elif isinstance(content, bytes):

                pass

            else:

                raise ValueError(
                    f"Unsupported content type for "
                    f"{safe_archive_path}"
                )

            archive.writestr(
                safe_archive_path,
                content
            )

        # ----------------------------------------------
        # ADD GENERATED PROJECT FILES
        # ----------------------------------------------

        generated_files = conversion_report.get(
            "generated_files",
            []
        )
        for generated in (
            generated_files
            if isinstance(generated_files, list)
            else []
        ):
            if not isinstance(generated, dict):
                continue
            generated_path = normalize_safe_path(
                generated.get("path")
            )
            generated_content = generated.get("content")
            if not generated_path or not isinstance(
                generated_content,
                str
            ):
                continue

            if generated_path.casefold() in included_files:
                generated_path = _available_generated_path(
                    generated_path,
                    included_files
                )

            archive.writestr(
                generated_path,
                generated_content.encode("utf-8")
            )
            included_files.add(generated_path.casefold())

        # ----------------------------------------------
        # ADD CONVERSION REPORT
        # ----------------------------------------------

        report_path = _available_generated_path(
            "CONVERSION_REPORT.json",
            included_files
        )

        safe_report = prepare_report(
            conversion_report
        )

        report_json = json.dumps(
            safe_report,
            indent=4,
            ensure_ascii=False,
            default=str
        )

        archive.writestr(
            report_path,
            report_json.encode("utf-8")
        )
        included_files.add(report_path.casefold())

        # ----------------------------------------------
        # ADD README
        # ----------------------------------------------

        readme_path = _available_generated_path(
            "CONVERSION_README.txt",
            included_files
        )

        readme = """AI MULTI-LANGUAGE PROJECT CONVERTER
VERSION 1.1

This archive was generated by the AI Multi-Language
Project Converter.

PROJECT CONTENTS:
- Successfully converted source files.
- Preserved readable original project files.
- CONVERSION_REPORT.json

CONVERSION REPORT:
The JSON report contains:
- File conversion statuses.
- Conversion statistics.
- Quality scores.
- Structural warnings.
- Validation statuses.
- Validation messages.
- Project-wide structure, import and dependency validation.
- Conversion errors.

VALIDATION INFORMATION:
- Python files receive syntax validation.
- Rust files receive compiler validation when rustc is installed.
- Java files receive compiler validation when javac is installed.
- C++ files receive compiler validation when g++ is installed.
- Project-wide validation is static and does not execute uploaded code.

IMPORTANT:
File-level compiler validation does not constitute whole-project compilation.
Static validation does not guarantee behavioral correctness.
The converter does not automatically execute generated programs.

Files marked as waiting for a translation provider have NOT
been translated.

Review the conversion and validation reports before using
the generated project.

Some unreadable or binary files may be omitted because their
original bytes are not available to the ZIP generator.
"""

        archive.writestr(
            readme_path,
            readme.encode("utf-8")
        )

    output.seek(0)

    return output.getvalue()
