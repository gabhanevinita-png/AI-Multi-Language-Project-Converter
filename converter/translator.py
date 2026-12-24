
import re
import time
import threading

from converter.translation_provider import (
    provider_manager,
    TranslationProviderError
)

SUPPORTED_LANGUAGES = ["Python", "Rust", "Java", "C++"]

MIN_REQUEST_INTERVAL = 2
MAX_SOURCE_SIZE = 100_000
MAX_CONTEXT_SIZE = 50_000
MAX_RESPONSE_SIZE = 200_000

_last_request_time = 0
_request_lock = threading.Lock()


def wait_for_request_slot():
    global _last_request_time

    with _request_lock:
        current_time = time.monotonic()
        elapsed = current_time - _last_request_time
        remaining = MIN_REQUEST_INTERVAL - elapsed

        if remaining > 0:
            time.sleep(remaining)

        _last_request_time = time.monotonic()


def clean_generated_code(code):

    if not isinstance(code, str):
        raise TranslationProviderError(
            "Gemini returned an invalid response."
        )

    code = code.strip()

    code = re.sub(
        r"^```(?:python|rust|java|cpp|c\+\+|cxx)?[^\n]*\n?",
        "",
        code,
        flags=re.IGNORECASE
    )
    code = re.sub(r"\n?```\s*$", "", code)
    code = re.sub(r"\n?```[A-Za-z]*\s*$", "", code)

    incomplete_markers = (
        "implementation omitted",
        "remaining implementation",
        "rest of the code",
        "[truncated]",
        "<truncated>",
        "todo: implement",
    )
    lowered = code.lower()
    if any(marker in lowered for marker in incomplete_markers):
        raise TranslationProviderError(
            "Gemini returned incomplete or truncated source code."
        )

    return code.strip()


def build_translation_prompt(
    source_code,
    source_language,
    target_language,
    project_context=None
):

    context_section = ""

    if project_context:

        context_section = f"""
PROJECT CONTEXT:

The following information comes from other files
in the same software project.

Use it only to understand imports, shared classes,
functions, modules and dependencies.

Do not copy unrelated code into the output.

{project_context}

END PROJECT CONTEXT.
"""

    return f"""
You are an expert software engineer and code migration specialist.

Convert the supplied code into the target programming language.

SOURCE LANGUAGE: {source_language}
TARGET LANGUAGE: {target_language}

RULES:
1. Preserve original functionality.
2. Preserve functions, classes and logic.
3. Preserve variable and function meanings.
4. Use standard target-language practices.
5. Include required imports.
6. Do not omit important logic.
7. Return complete source code only.
8. Do not use Markdown code fences.
9. Do not include explanations.
10. Do not invent functionality.
11. Use project context to understand relationships.
12. Do not assume a dependency has an equivalent library
    unless you can identify a suitable alternative.
13. Preserve relevant interfaces and function signatures.

{context_section}

LANGUAGE-SPECIFIC WHOLE-PROJECT GUIDANCE:
- Python to Rust: use static types, ownership/borrowing, structs, enums,
  Result/Option, idiomatic collections, and Rust mod/use paths. Do not invent crate versions.
- Rust to Python: preserve public interfaces, structs/enums, ownership
  semantics, Option/Result behavior, iterators and module relationships.
- Python to Java: use classes, interfaces, packages, checked/unchecked
  exception intent, generics and Java collections; preserve public types.
- Java to Python: preserve package/type boundaries, public methods,
  inheritance, exceptions and collection semantics as straightforward Python modules.
- Python to C++: use classes/structs, headers/sources, namespaces,
  RAII, STL containers, exceptions or explicit result types and include guards.
- C++ to Python: preserve public classes/functions, namespaces, RAII intent,
  exceptions, templates/generics and container behavior.
- Rust to Java: map structs/enums to classes/records/enums, ownership and
  lifetimes to Java references, Result/Option to explicit Java checks or Optional.
- Java to Rust: map classes/interfaces/packages, checked exceptions and
  inheritance carefully; prefer structs/enums/traits and explicit Result/Option.
- Rust to C++: preserve structs/enums, traits, ownership intent, RAII,
  Result/error behavior, modules/namespaces and STL representations.
- C++ to Rust: preserve classes, inheritance, namespaces, templates,
  pointers/ownership intent, exceptions and STL iteration.
- Java to C++: preserve packages/classes/interfaces, inheritance,
  exceptions, generics and collections using namespaces/headers/STL.
- C++ to Java: preserve namespaces/classes/headers, templates,
  ownership intent, exceptions and STL collections.
- Preserve cross-file imports and public interfaces supplied in context.
- Mark uncertain dependency replacements as comments or manual-review
  requirements instead of inventing APIs or versions.

SOURCE CODE:
{source_code}
"""


def convert_code(
    source_code,
    source_language,
    target_language,
    project_context=None
):

    if not isinstance(source_code, str) or not source_code.strip():
        raise ValueError("Source code cannot be empty.")

    if len(source_code.encode("utf-8")) > MAX_SOURCE_SIZE:
        raise ValueError(
            "Source code exceeds the 100 KB translation limit."
        )

    if source_language not in SUPPORTED_LANGUAGES:
        raise ValueError("Unsupported source language.")

    if target_language not in SUPPORTED_LANGUAGES:
        raise ValueError("Unsupported target language.")

    if source_language == target_language:
        raise ValueError(
            "Source and target languages must differ."
        )

    if project_context is not None:

        if not isinstance(project_context, str):
            raise ValueError(
                "Project context must be a string."
            )

        if len(project_context.encode("utf-8")) > MAX_CONTEXT_SIZE:
            raise ValueError(
                "Project context exceeds the 50 KB limit."
            )

    prompt = build_translation_prompt(
        source_code,
        source_language,
        target_language,
        project_context
    )

    try:
        provider_manager.select_provider("Gemini")

        wait_for_request_slot()

        converted_code = provider_manager.translate(prompt)

        converted_code = clean_generated_code(converted_code)

        if not converted_code:
            raise TranslationProviderError(
                "Gemini returned empty converted code."
            )

        if len(converted_code.encode("utf-8")) > MAX_RESPONSE_SIZE:
            raise TranslationProviderError(
                "Gemini response exceeded the 200 KB limit."
            )

        return converted_code

    except TranslationProviderError:
        raise

    except Exception as error:

        error_message = str(error)
        upper_error = error_message.upper()

        if "429" in error_message or "RESOURCE_EXHAUSTED" in upper_error:
            message = "Gemini rate limit reached. Try again later."

        elif "503" in error_message or "UNAVAILABLE" in upper_error:
            message = "Gemini is temporarily overloaded."

        elif "504" in error_message or "DEADLINE_EXCEEDED" in upper_error:
            message = "Gemini request timed out."

        else:
            message = f"Code conversion failed: {error_message}"

        raise TranslationProviderError(message) from error
