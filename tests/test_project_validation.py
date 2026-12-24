import unittest
import io
import json
import zipfile
from unittest.mock import patch

from converter.dependency_validator import validate_dependency_mappings
from converter.dependency_mapper import map_dependencies
from converter.import_analyzer import analyze_imports
from converter.project_converter import prepare_project_conversion
from converter.project_reader import read_project_files
from converter.project_validator import validate_complete_project
from converter.project_conversion_pipeline import run_complete_project_conversion
from converter.structure_validator import (
    validate_project_structure,
    validate_rust_project,
    validate_java_project,
    validate_cpp_project
)
from converter.zip_generator import generate_project_zip, prepare_report


class ImportAnalyzerTests(unittest.TestCase):

    def test_separates_internal_standard_third_party_and_unresolved(self):
        project_files = [
            {
                "path": "src/app.py",
                "content": (
                    "import os\n"
                    "import requests\n"
                    "import plugin_not_in_project\n"
                    "from .helpers import run\n"
                )
            },
            {"path": "src/helpers.py", "content": "def run():\n    pass\n"},
            {"path": "requirements.txt", "content": "requests==2.31.0\n"}
        ]

        report = analyze_imports(project_files)
        statuses = {
            item["import"]: item["status"]
            for item in report["imports"]
        }

        self.assertEqual(statuses["os"], "standard_library")
        self.assertEqual(statuses["requests"], "third_party")
        self.assertEqual(statuses["plugin_not_in_project"], "unresolved")
        self.assertEqual(statuses["src.helpers"], "project_internal")
        self.assertEqual(report["summary"]["confirmed_missing"], 0)

    def test_explicit_relative_import_without_project_target_is_missing(self):
        report = analyze_imports([
            {"path": "pkg/app.py", "content": "from .missing import value\n"}
        ])

        self.assertEqual(
            report["imports"][0]["status"],
            "confirmed_missing"
        )

    def test_cpp_angle_headers_are_not_marked_missing(self):
        report = analyze_imports([
            {
                "path": "main.cpp",
                "content": "#include <iostream>\n#include <vendor/lib.h>\n"
            }
        ])

        self.assertEqual(
            [item["status"] for item in report["imports"]],
            ["standard_library", "third_party"]
        )


class ProjectValidationTests(unittest.TestCase):

    def test_structure_reports_unsafe_duplicate_empty_and_missing_source(self):
        report = validate_project_structure(
            [
                {"path": "A.py", "content": ""},
                {"path": "a.py", "content": "print('x')"},
                {"path": "../bad.py", "content": "pass"}
            ],
            expected_source_paths=["out/missing.rs"]
        )

        error_codes = {item["code"] for item in report["errors"]}
        warning_codes = {item["code"] for item in report["warnings"]}
        self.assertTrue({
            "unsafe_path", "duplicate_path", "missing_expected_source"
        }.issubset(error_codes))
        self.assertIn("empty_file", warning_codes)
        self.assertIn("missing_manifest", warning_codes)

    def test_dependency_mapping_reports_candidate_and_manual_review(self):
        mapped_results = map_dependencies(
            [
                {"dependency": "requests", "file": "app.py"},
                {"dependency": "mystery", "file": "app.py"}
            ],
            "Python",
            "Rust"
        )
        report = validate_dependency_mappings(
            mapped_results,
            [
                {"dependency": "requests", "file": "app.py"},
                {"dependency": "mystery", "file": "app.py"}
            ]
        )

        self.assertEqual(report["summary"]["mapped"], 1)
        self.assertEqual(report["summary"]["unmapped"], 1)
        self.assertEqual(report["summary"]["manual_reviewable"], 1)

    def test_project_validation_uses_converted_content_in_reconstruction(self):
        report = validate_complete_project(
            project_files=[
                {"path": "src/main.py", "content": "import old_module\n"},
                {"path": "src/helper.py", "content": "value = 1\n"},
                {"path": "requirements.txt", "content": ""}
            ],
            conversion_results=[
                {
                    "original_path": "src/main.py",
                    "target_path": "src/main.py",
                    "status": "Converted",
                    "converted_content": "import generated_module\n"
                }
            ],
            source_language="Python",
            target_language="Python"
        )

        analyzed_files = {
            item["file"] for item in report["imports"]["imports"]
        }
        imported_names = {
            item["import"] for item in report["imports"]["imports"]
        }
        self.assertIn("src/main.py", analyzed_files)
        self.assertIn("generated_module", imported_names)
        self.assertNotIn("old_module", imported_names)
        self.assertEqual(
            report["imports"]["summary"]["unresolved"],
            1
        )
        self.assertIn(
            "Unresolved imports are not asserted to be missing.",
            report["limitations"]
        )

    def test_zip_report_is_included_and_contains_no_source_code(self):
        report = {
            "total_files": 1,
            "converted": 1,
            "validation_summary": {"syntax_valid": 1},
            "project_validation": {
                "status": "passed",
                "errors": []
            },
            "files": [
                {
                    "original_path": "main.py",
                    "original_content": "SECRET SOURCE",
                    "converted_content": "MORE SOURCE",
                    "validation_status": "Syntax valid"
                }
            ]
        }

        safe_report = prepare_report(report)
        zip_bytes = generate_project_zip(
            original_files=[
                {"path": "main.py", "content": "print('source')"}
            ],
            conversion_results=[
                {
                    "status": "Converted",
                    "original_path": "main.py",
                    "target_path": "main.py",
                    "converted_content": "print('converted')"
                }
            ],
            conversion_report=report
        )

        self.assertFalse(
            any(
                key in {"original_content", "converted_content", "content"}
                for key in safe_report["files"][0]
            )
        )
        self.assertIn("project_validation", safe_report)

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as archive:
            self.assertIn("CONVERSION_REPORT.json", archive.namelist())
            archived_report = json.loads(
                archive.read("CONVERSION_REPORT.json")
            )
            self.assertEqual(
                archived_report["validation_summary"]["syntax_valid"],
                1
            )
            self.assertIn("project_validation", archived_report)

    def test_zip_preserves_binary_and_text_non_source_files(self):
        uploaded = io.BytesIO()
        binary_content = b"\x00\xff\x10asset-data"
        with zipfile.ZipFile(uploaded, "w") as archive:
            archive.writestr("src/main.py", "print('source')\n")
            archive.writestr("assets/icon.bin", binary_content)
            archive.writestr("docs/readme.md", "Project readme")

        original_files = read_project_files(uploaded.getvalue())
        zip_bytes = generate_project_zip(
            original_files=original_files,
            conversion_results=[],
            conversion_report={"files": []}
        )

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as archive:
            self.assertEqual(
                archive.read("assets/icon.bin"),
                binary_content
            )
            self.assertEqual(
                archive.read("docs/readme.md").decode("utf-8"),
                "Project readme"
            )

    def test_zip_replaces_converted_source_and_keeps_other_files(self):
        original_files = [
            {"path": "src/main.py", "content": "print('source')\n"},
            {"path": "assets/config.json", "content": '{"enabled": true}'}
        ]
        conversion_results = [
            {
                "status": "Converted",
                "original_path": "src/main.py",
                "target_path": "src/main.rs",
                "converted_content": "fn main() {}\n"
            }
        ]

        zip_bytes = generate_project_zip(
            original_files,
            conversion_results,
            {"files": []}
        )

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as archive:
            self.assertNotIn("src/main.py", archive.namelist())
            self.assertEqual(
                archive.read("src/main.rs").decode("utf-8"),
                "fn main() {}\n"
            )
            self.assertEqual(
                archive.read("assets/config.json").decode("utf-8"),
                '{"enabled": true}'
            )

    def test_zip_reserves_report_names_without_overwriting_project_files(self):
        zip_bytes = generate_project_zip(
            original_files=[
                {
                    "path": "CONVERSION_REPORT.json",
                    "content": '{"original": true}'
                },
                {
                    "path": "CONVERSION_README.txt",
                    "content": "Original README"
                }
            ],
            conversion_results=[],
            conversion_report={
                "validation_summary": {"syntax_valid": 2},
                "project_validation": {"status": "passed"}
            }
        )

        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as archive:
            names = archive.namelist()
            generated_reports = [
                name for name in names
                if name.endswith("CONVERSION_REPORT.json")
            ]
            self.assertEqual(
                archive.read("CONVERSION_REPORT.json").decode("utf-8"),
                '{"original": true}'
            )
            self.assertEqual(
                archive.read("CONVERSION_README.txt").decode("utf-8"),
                "Original README"
            )
            self.assertIn(
                "converter_reports/CONVERSION_REPORT.json",
                generated_reports
            )
            self.assertIn(
                "converter_reports/CONVERSION_README.txt",
                names
            )

    def test_conversion_preparation_skips_existing_target_path(self):
        jobs = prepare_project_conversion(
            [
                {"path": "src/main.py", "content": "print('source')"},
                {"path": "src/main.rs", "content": "fn main() {}"}
            ],
            "Python",
            "Rust"
        )

        self.assertEqual(
            jobs[0]["status"],
            "Skipped: duplicate target path"
        )

    def test_mocked_python_to_rust_pipeline_fixture(self):
        project_files = [
            {
                "path": "main.py",
                "content": (
                    "from utils import greet\n"
                    "from models import User\n\n"
                    "def main():\n"
                    "    user = User('Ada')\n"
                    "    print(greet(user.name))\n"
                )
            },
            {
                "path": "utils.py",
                "content": "def greet(name):\n    return 'Hello ' + name\n"
            },
            {
                "path": "models.py",
                "content": "class User:\n    def __init__(self, name):\n        self.name = name\n"
            },
            {
                "path": "requirements.txt",
                "content": "requests==2.31.0\n"
            }
        ]

        def mock_gemini(prompt):
            if "print(greet" in prompt or "main()" in prompt:
                return "fn main() {}\n"
            return "pub fn converted() {}\n"

        with (
            patch(
                "converter.translator.wait_for_request_slot",
                return_value=None
            ),
            patch(
                "converter.translation_provider.ask_gemini",
                side_effect=mock_gemini
            )
        ):
            pipeline = run_complete_project_conversion(
                project_files,
                "Python",
                "Rust",
                enable_translation=True
            )

        results = pipeline["results"]
        converted = [
            item for item in results
            if item["status"] == "Converted"
        ]
        self.assertEqual(len(converted), 3)
        self.assertTrue(
            any(
                item["target_path"] == "src/main.rs"
                for item in converted
            )
        )
        self.assertGreater(
            len(pipeline["graph"]["internal_imports"]),
            0
        )
        cargo = [
            item for item in pipeline["generated_files"]
            if item["path"] == "Cargo.toml"
        ]
        self.assertEqual(len(cargo), 1)
        self.assertIn("[package]", cargo[0]["content"])
        self.assertIn("[dependencies]", cargo[0]["content"])
        self.assertIn("test_suggestions", pipeline["report"])
        self.assertIn("manual_review_checklist", pipeline["report"])
        self.assertFalse(
            pipeline["report"]["behavioral_comparison"]["executed"]
        )

    def test_rust_module_and_cargo_validation(self):
        report = validate_rust_project([
            {
                "path": "Cargo.toml",
                "content": (
                    '[package]\nname = "demo"\n'
                    'version = "0.1.0"\nedition = "2021"\n'
                    '\n[dependencies]\n'
                )
            },
            {
                "path": "src/main.rs",
                "content": "mod models;\nfn main() {}\n"
            },
            {
                "path": "src/models.rs",
                "content": "pub struct User;\n"
            }
        ])
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["summary"]["errors"], 0)

        missing = validate_rust_project([
            {
                "path": "Cargo.toml",
                "content": "[package]\nname = 'invalid'\n"
            },
            {
                "path": "src/main.rs",
                "content": "mod missing;\nfn main() {}\n"
            }
        ])
        error_codes = {item["code"] for item in missing["errors"]}
        self.assertIn("invalid_cargo_manifest", error_codes)
        self.assertIn("missing_rust_module", error_codes)

    def test_all_supported_conversion_directions_have_safe_targets(self):
        from converter.project_conversion_pipeline import target_project_path

        directions = [
            ("Python", "Rust"), ("Rust", "Python"),
            ("Python", "Java"), ("Java", "Python"),
            ("Python", "C++"), ("C++", "Python"),
            ("Rust", "Java"), ("Java", "Rust"),
            ("Rust", "C++"), ("C++", "Rust"),
            ("Java", "C++"), ("C++", "Java")
        ]

        for source, target in directions:
            extension = {
                "Python": ".py",
                "Rust": ".rs",
                "Java": ".java",
                "C++": ".cpp"
            }[source]
            target_path = target_project_path(
                "pkg/module" + extension,
                source,
                target
            )
            self.assertIsInstance(target_path, str)
            self.assertTrue(target_path)
            self.assertNotIn("..", target_path)

    def test_generated_project_manifests_are_connected(self):
        from converter.project_conversion_pipeline import (
            generate_java_maven_config,
            generate_cpp_cmake_config,
            generate_python_project_config
        )

        java = generate_java_maven_config("demo project")
        cpp = generate_cpp_cmake_config("demo project")
        python = generate_python_project_config(
            [{"path": "requirements.txt", "content": "requests==2.31.0\n"}],
            "demo project"
        )

        self.assertIn("<project", java)
        self.assertIn("maven.compiler.release", java)
        self.assertIn("cmake_minimum_required", cpp)
        self.assertIn("project(", cpp)
        self.assertIn("[project]", python)
        self.assertIn("requests==2.31.0", python)

    def test_java_and_cpp_validator_reports(self):
        java = validate_java_project([
            {
                "path": "pom.xml",
                "content": "<project></project>"
            },
            {
                "path": "src/main/java/demo/Bad.java",
                "content": "package demo; public class Other {}"
            }
        ])
        self.assertIn(
            "java_public_type_filename",
            {item["code"] for item in java["errors"]}
        )

        cpp = validate_cpp_project([
            {
                "path": "CMakeLists.txt",
                "content": "project(demo LANGUAGES CXX)\n"
            },
            {
                "path": "src/main.cpp",
                "content": '#include "missing.hpp"\nint main() { return 0; }\n'
            }
        ])
        self.assertIn(
            "unresolved_cpp_header",
            {item["code"] for item in cpp["warnings"]}
        )


if __name__ == "__main__":
    unittest.main()
