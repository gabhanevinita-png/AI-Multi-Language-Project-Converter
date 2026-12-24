
from collections import Counter
import re


def extract_code_structure(code, language=None):
    """Extract basic structural information from source code."""

    if not isinstance(code, str):
        code = ""

    functions = set()
    classes = set()

    if language == "Python":
        functions.update(
            re.findall(
                r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)",
                code,
                re.MULTILINE
            )
        )

        classes.update(
            re.findall(
                r"^\s*class\s+([A-Za-z_]\w*)",
                code,
                re.MULTILINE
            )
        )

    elif language == "Rust":
        functions.update(
            re.findall(
                r"\b(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)",
                code
            )
        )

        classes.update(
            re.findall(
                r"\b(?:pub\s+)?(?:struct|enum|trait)\s+([A-Za-z_]\w*)",
                code
            )
        )

    elif language == "Java":

        classes.update(
            re.findall(
                r"\b(?:class|interface|enum|record)\s+([A-Za-z_]\w*)",
                code
            )
        )

        functions.update(
            re.findall(
                r"\b(?:public|private|protected)?\s*"
                r"(?:static\s+)?(?:final\s+)?"
                r"[\w<>\[\],.?]+\s+"
                r"([A-Za-z_]\w*)\s*\([^;{}]*\)\s*"
                r"(?:throws\s+[\w., ]+)?\s*\{",
                code
            )
        )

    elif language == "C++":

        classes.update(
            re.findall(
                r"\b(?:class|struct|union)\s+([A-Za-z_]\w*)",
                code
            )
        )

        functions.update(
            re.findall(
                r"^[ \t]*(?:[\w:*&<>,~]+\s+)+"
                r"([A-Za-z_]\w*)\s*\([^;]*\)\s*"
                r"(?:const\s*)?(?:noexcept\s*)?\{",
                code,
                re.MULTILINE
            )
        )

    return {
        "functions": functions,
        "classes": classes
    }


def evaluate_file_quality(result):

    source = result.get("original_content", "")
    output = result.get("converted_content", "")

    source_language = result.get("source_language")
    target_language = result.get("target_language")

    quality = {
        "score": 0,
        "warnings": [],
        "source_functions": 0,
        "output_functions": 0,
        "source_classes": 0,
        "output_classes": 0,
        "missing_functions": [],
        "missing_classes": [],
        "length_ratio": 0
    }

    if result.get("status") != "Converted":
        quality["warnings"].append(
            "File was not successfully converted."
        )
        return quality

    if not isinstance(source, str) or not isinstance(output, str):
        quality["warnings"].append(
            "Source or output content is unavailable."
        )
        return quality

    source_structure = extract_code_structure(
        source,
        source_language
    )

    output_structure = extract_code_structure(
        output,
        target_language
    )

    source_functions = source_structure["functions"]
    output_functions = output_structure["functions"]

    source_classes = source_structure["classes"]
    output_classes = output_structure["classes"]

    quality["source_functions"] = len(source_functions)
    quality["output_functions"] = len(output_functions)

    quality["source_classes"] = len(source_classes)
    quality["output_classes"] = len(output_classes)
    quality["missing_functions"] = sorted(
        source_functions - output_functions
    )
    quality["missing_classes"] = sorted(
        source_classes - output_classes
    )

    source_length = max(len(source.strip()), 1)
    output_length = len(output.strip())

    ratio = output_length / source_length

    quality["length_ratio"] = round(ratio, 2)

    score = 100

    if output_length == 0:
        quality["warnings"].append(
            "Generated output is empty."
        )
        return quality

    if ratio < 0.25:
        score -= 35
        quality["warnings"].append(
            "Output is significantly shorter than source."
        )

    elif ratio < 0.5:
        score -= 15
        quality["warnings"].append(
            "Output is considerably shorter than source."
        )

    # Cross-language function count comparison
    if len(source_functions) > len(output_functions):

        missing = len(source_functions) - len(output_functions)

        score -= min(30, missing * 10)

        quality["warnings"].append(
            f"Potentially missing functions: {missing}"
        )

    # Cross-language class count comparison
    if len(source_classes) > len(output_classes):

        missing = len(source_classes) - len(output_classes)

        score -= min(30, missing * 15)

        quality["warnings"].append(
            f"Potentially missing classes or structures: {missing}"
        )

    if output.strip().lower() in {
        "pass",
        "todo",
        "not implemented",
        "implementation omitted"
    }:
        score -= 50

        quality["warnings"].append(
            "Generated output appears incomplete."
        )

    if result.get("project_context_used"):
        quality["warnings"].append(
            "Related project files were supplied as context. "
            "Cross-file compatibility still requires validation."
        )

    quality["score"] = max(0, min(100, score))

    if not quality["warnings"]:
        quality["warnings"].append(
            "No basic structural warnings detected. "
            "Compilation and behavioral correctness are not verified."
        )

    return quality


def generate_conversion_report(results):

    status_counts = Counter(
        result.get("status", "Unknown")
        for result in results
    )

    total_files = len(results)

    converted = status_counts.get("Converted", 0)
    failed = status_counts.get("Conversion failed", 0)

    waiting = status_counts.get(
        "Waiting for translation provider", 0
    )
    preserved = sum(
        count
        for status, count in status_counts.items()
        if status.startswith("Preserved")
    )

    skipped = sum(
        count
        for status, count in status_counts.items()
        if status.startswith("Skipped")
    )

    quality_scores = []
    context_used = 0

    for result in results:

        if result.get("status") == "Converted":

            quality = evaluate_file_quality(result)

            result["quality"] = quality

            quality_scores.append(
                quality["score"]
            )

        else:

            result["quality"] = None

        if result.get("project_context_used"):
            context_used += 1

    average_quality = (
        round(sum(quality_scores) / len(quality_scores), 2)
        if quality_scores else 0
    )

    high_quality = sum(
        1 for score in quality_scores
        if score >= 80
    )

    low_quality = sum(
        1 for score in quality_scores
        if score < 50
    )
    potentially_missing_functions = sorted({
        name
        for result in results
        if isinstance(result.get("quality"), dict)
        for name in result["quality"].get(
            "missing_functions",
            []
        )
    })
    potentially_missing_classes = sorted({
        name
        for result in results
        if isinstance(result.get("quality"), dict)
        for name in result["quality"].get(
            "missing_classes",
            []
        )
    })

    return {
        "total_files": total_files,
        "converted": converted,
        "failed": failed,
        "preserved": preserved,
        "skipped": skipped,
        "waiting": waiting,
        "other": (
            total_files
            - converted
            - failed
            - skipped
            - waiting
        ),
        "success_rate": round(
            converted / total_files * 100, 2
        ) if total_files else 0,
        "average_quality_score": average_quality,
        "high_quality_files": high_quality,
        "low_quality_files": low_quality,
        "context_used_files": context_used,
        "potentially_missing_functions": potentially_missing_functions,
        "potentially_missing_classes": potentially_missing_classes,
        "status_breakdown": dict(status_counts),
        "files": results
    }
