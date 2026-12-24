
import sys
from pathlib import Path

import streamlit as st
import pandas as pd

# Streamlit can launch this file from a directory that is not the project root.
# Add the project root explicitly while preserving normal package imports.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from converter.analyzer import analyze_project
from converter.project_reader import read_project_files
from converter.dependency_analyzer import analyze_project_dependencies
from converter.dependency_mapper import map_dependencies
from converter.project_converter import prepare_project_conversion
from converter.project_conversion_pipeline import (
    run_complete_project_conversion
)
from converter.validation_engine import (
    validate_conversion_results,
    get_validation_summary,
    validate_complete_project
)
from converter.zip_generator import generate_project_zip


# ==================================================
# PAGE CONFIGURATION
# ==================================================

st.set_page_config(
    page_title="AI Multi-Language Project Converter",
    page_icon="🔄",
    layout="wide"
)

st.title("🔄 AI Multi-Language Project Converter")
st.caption("Development Version 1.1")

st.markdown(
    """
    Analyze software projects, detect dependencies,
    translate source files using AI, validate generated code,
    and download converted project archives.
    """
)


# ==================================================
# SESSION STATE
# ==================================================

defaults = {
    "project_files": [],
    "analysis_result": None,
    "dependencies": [],
    "mapping_results": [],
    "prepared_jobs": [],
    "conversion_results": [],
    "conversion_report": None,
    "generated_project_zip": None,
    "validation_results": [],
    "validation_summary": None,
    "project_validation_report": None
}

for key, value in defaults.items():

    if key not in st.session_state:
        st.session_state[key] = value


# ==================================================
# SIDEBAR SETTINGS
# ==================================================

st.sidebar.header("Project Settings")

LANGUAGES = ["Python", "Rust", "Java", "C++"]

source_language = st.sidebar.selectbox(
    "Source Language",
    LANGUAGES,
    index=0
)

target_options = [
    language for language in LANGUAGES
    if language != source_language
]

target_language = st.sidebar.selectbox(
    "Target Language",
    target_options
)

st.sidebar.divider()

st.sidebar.subheader("Translation Provider")

enable_gemini = st.sidebar.checkbox(
    "Enable Gemini AI Translation",
    value=False,
    help="Each eligible source file makes an individual Gemini API request."
)

if enable_gemini:

    st.sidebar.success("Gemini translation enabled")

    st.sidebar.warning(
        "API usage may consume quota or incur charges. "
        "Review your project before conversion."
    )

else:

    st.sidebar.info("Gemini translation is disabled.")

st.sidebar.caption("Provider: Google Gemini")


# ==================================================
# 1. PROJECT UPLOAD
# ==================================================

st.header("1. Upload Your Project")

uploaded_file = st.file_uploader(
    "Upload your project ZIP",
    type=["zip"]
)

if st.button("Analyze and Read Project", type="primary"):

    if uploaded_file is None:

        st.warning("Please upload a ZIP file.")

    else:

        try:

            zip_data = uploaded_file.getvalue()

            analysis = analyze_project(uploaded_file)

            project_files = read_project_files(zip_data)

            dependencies = analyze_project_dependencies(
                project_files
            )

            st.session_state.analysis_result = analysis
            st.session_state.project_files = project_files
            st.session_state.dependencies = dependencies

            st.session_state.mapping_results = []
            st.session_state.prepared_jobs = []
            st.session_state.conversion_results = []
            st.session_state.conversion_report = None
            st.session_state.generated_project_zip = None

            st.session_state.validation_results = []
            st.session_state.validation_summary = None
            st.session_state.project_validation_report = None

            st.success(
                "Project analysis and dependency detection completed!"
            )

        except Exception as error:

            st.error(f"Project analysis failed: {error}")


# ==================================================
# 2. PROJECT ANALYSIS
# ==================================================

if st.session_state.analysis_result:

    analysis = st.session_state.analysis_result

    st.header("2. Project Analysis")

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Total Files",
        analysis["total_files"]
    )

    col2.metric(
        "Detected Language",
        analysis["detected_language"]
    )

    col3.metric(
        "Readable Files",
        sum(
            1 for file in st.session_state.project_files
            if file.get("content") is not None
        )
    )

    st.subheader("Language Distribution")

    language_data = pd.DataFrame(
        list(analysis["language_count"].items()),
        columns=["Language", "Files"]
    )

    if not language_data.empty:

        st.bar_chart(
            language_data.set_index("Language")
        )

    st.write(
        "**Source Code Files:**",
        sum(
            1 for file in st.session_state.project_files
            if file.get("is_source_code")
        )
    )

    st.subheader("Configuration Files")

    for config in analysis["config_files"]:
        st.write(f"📄 {config}")


# ==================================================
# 3. PROJECT FILE EXPLORER
# ==================================================

if st.session_state.project_files:

    st.header("3. Project File Explorer")

    file_df = pd.DataFrame(
        st.session_state.project_files
    )

    if not file_df.empty:

        display_columns = [
            column for column in [
                "path",
                "extension",
                "is_source_code",
                "is_text",
                "status"
            ]
            if column in file_df.columns
        ]

        st.dataframe(
            file_df[display_columns],
            use_container_width=True
        )


# ==================================================
# 4. FILE VIEWER
# ==================================================

if st.session_state.project_files:

    st.header("4. View Project Files")

    readable_files = [
        file for file in st.session_state.project_files
        if file.get("content") is not None
    ]

    if readable_files:

        selected_path = st.selectbox(
            "Choose a file",
            [file["path"] for file in readable_files]
        )

        selected_file = next(
            file for file in readable_files
            if file["path"] == selected_path
        )

        st.write(f"Selected file: {selected_path}")

        st.code(
            selected_file["content"],
            language="text"
        )

        st.download_button(
            "Download Selected File",
            data=selected_file["content"],
            file_name=selected_path.split("/")[-1],
            mime="text/plain",
            key="download_selected_file"
        )

    else:

        st.info("No readable text files found.")


# ==================================================
# 5. DEPENDENCY ANALYSIS
# ==================================================

if st.session_state.analysis_result:

    st.header("5. Dependency Analysis")

    dependencies = st.session_state.dependencies

    st.metric(
        "Detected Dependencies",
        len(dependencies)
    )

    if dependencies:

        dependency_df = pd.DataFrame(dependencies)

        st.dataframe(
            dependency_df,
            use_container_width=True
        )

        st.download_button(
            "Download Dependency Report",
            data=dependency_df.to_csv(index=False),
            file_name="dependency_report.csv",
            mime="text/csv"
        )

    else:

        st.info("No dependencies detected.")


# ==================================================
# 6. DEPENDENCY MAPPING
# ==================================================

if st.session_state.analysis_result:

    st.header("6. Dependency Mapping Engine")

    st.write(
        f"Mapping dependencies from {source_language} "
        f"to {target_language}."
    )

    if st.button("Map Dependencies"):

        try:

            results = map_dependencies(
                st.session_state.dependencies,
                source_language,
                target_language
            )

            st.session_state.mapping_results = results

            st.success("Dependency mapping completed!")

        except Exception as error:

            st.error(f"Dependency mapping failed: {error}")

    mapping_results = st.session_state.mapping_results

    if mapping_results:

        mapping_df = pd.DataFrame(mapping_results)

        mapped = sum(
            1 for item in mapping_results
            if item["status"] == "Equivalent candidate found"
        )

        manual = len(mapping_results) - mapped

        col1, col2 = st.columns(2)

        col1.metric("Mapped Candidates", mapped)
        col2.metric("Manual Review Required", manual)

        st.caption(
            "Library mappings are suggestions, not guaranteed "
            "drop-in replacements."
        )

        st.dataframe(
            mapping_df,
            use_container_width=True
        )

        st.download_button(
            "Download Mapping Report",
            data=mapping_df.to_csv(index=False),
            file_name="dependency_mapping.csv",
            mime="text/csv"
        )


# ==================================================
# 7. CONVERSION PREPARATION
# ==================================================

if st.session_state.analysis_result:

    st.header("7. Conversion Preparation")

    st.write("Source Language:", source_language)
    st.write("Target Language:", target_language)

    if st.button("Prepare Conversion Jobs"):

        try:

            prepared = prepare_project_conversion(
                st.session_state.project_files,
                source_language,
                target_language
            )

            st.session_state.prepared_jobs = prepared

            st.session_state.conversion_results = []
            st.session_state.conversion_report = None
            st.session_state.generated_project_zip = None

            st.session_state.validation_results = []
            st.session_state.validation_summary = None
            st.session_state.project_validation_report = None

            st.success("Conversion jobs prepared!")

        except Exception as error:

            st.error(f"Preparation failed: {error}")

    if st.session_state.prepared_jobs:

        prepared_df = pd.DataFrame(
            st.session_state.prepared_jobs
        )

        columns = [
            "original_path",
            "target_path",
            "source_language",
            "target_language",
            "status"
        ]

        st.dataframe(
            prepared_df[columns],
            use_container_width=True
        )

        st.download_button(
            "Download Preparation Report",
            data=prepared_df[columns].to_csv(index=False),
            file_name="conversion_preparation.csv",
            mime="text/csv"
        )


# ==================================================
# 8. MULTI-FILE CONVERSION PIPELINE
# ==================================================

if st.session_state.prepared_jobs:

    st.header("8. Multi-File Conversion Pipeline")

    eligible_count = sum(
        1 for job in st.session_state.prepared_jobs
        if job["status"] == "Ready for conversion"
    )

    st.metric(
        "Files Eligible for Translation",
        eligible_count
    )

    if enable_gemini:

        st.success(
            "Gemini is enabled. Project context will be "
            "provided for eligible files when available."
        )

    else:

        st.warning(
            "Gemini is disabled. Files will remain unchanged "
            "and be marked as waiting for a translation provider."
        )

    st.caption(
        "Each eligible file is processed independently. "
        "A failed file will not stop the remaining files."
    )

    if st.button("Run Conversion Pipeline", type="primary"):
        progress = st.progress(0)
        status_text = st.empty()
        total = len(st.session_state.prepared_jobs)

        def update_progress(index, file_total, path):
            progress.progress(index / file_total)
            status_text.write(
                f"Processing {index}/{file_total}: {path}"
            )

        pipeline_output = run_complete_project_conversion(
            st.session_state.project_files,
            source_language,
            target_language,
            enable_translation=enable_gemini,
            progress_callback=update_progress
        )

        results = pipeline_output["results"]
        report = pipeline_output["report"]
        current_mappings = pipeline_output["mapping_results"]

        # ==================================================
        # AUTOMATIC VALIDATION
        # ==================================================

        status_text.write(
            "Validating converted files..."
        )

        validated_results = validate_conversion_results(
            results
        )

        validation_summary = get_validation_summary(
            validated_results
        )

        # Whole-project checks run only after file-level validation.

        status_text.write(
            "Validating converted project structure, imports and dependencies..."
        )

        project_validation_report = validate_complete_project(
            st.session_state.project_files,
            validated_results,
            source_language=source_language,
            target_language=target_language,
            dependencies=st.session_state.dependencies,
            mapping_results=current_mappings
        )

        # Store validated results and the consolidated project report.

        st.session_state.conversion_results = validated_results

        st.session_state.validation_results = validated_results

        st.session_state.validation_summary = validation_summary

        st.session_state.mapping_results = current_mappings

        st.session_state.project_validation_report = (
            project_validation_report
        )

        # Include validation results in the main report.

        report["files"] = validated_results

        report["validation_summary"] = validation_summary

        report["project_validation"] = project_validation_report

        st.session_state.conversion_report = report

        st.session_state.generated_project_zip = None

        status_text.success(
            "Conversion and validation completed!"
        )

        st.success(
            f"Successfully converted {report['converted']} "
            f"of {total} processed files."
        )


# ==================================================
# 9. CONVERSION REPORT
# ==================================================

if st.session_state.conversion_report:

    st.header("9. Conversion Report")

    report = st.session_state.conversion_report

    col1, col2, col3 = st.columns(3)

    col1.metric("Total Files", report["total_files"])
    col2.metric("Converted", report["converted"])
    col3.metric("Waiting", report["waiting"])

    col4, col5, col6 = st.columns(3)

    col4.metric("Failed", report["failed"])
    col5.metric("Skipped", report["skipped"])

    col6.metric(
        "Success Rate",
        f"{report['success_rate']}%"
    )

    # ==================================================
    # STATUS BREAKDOWN
    # ==================================================

    st.subheader("Status Breakdown")

    status_df = pd.DataFrame(
        list(report["status_breakdown"].items()),
        columns=["Status", "Files"]
    )

    st.dataframe(
        status_df,
        use_container_width=True
    )

    # ==================================================
    # QUALITY INTELLIGENCE
    # ==================================================

    st.divider()

    st.subheader("🧠 Conversion Quality Intelligence")

    average_quality = report.get(
        "average_quality_score", 0
    )

    high_quality = report.get(
        "high_quality_files", 0
    )

    low_quality = report.get(
        "low_quality_files", 0
    )

    context_used = report.get(
        "context_used_files", 0
    )

    q1, q2, q3, q4 = st.columns(4)

    q1.metric(
        "Average Quality Score",
        f"{average_quality}/100"
    )

    q2.metric(
        "High Quality Files",
        high_quality
    )

    q3.metric(
        "Low Quality Files",
        low_quality
    )

    q4.metric(
        "Context-Aware Conversions",
        context_used
    )

    st.caption(
        "Quality scores are heuristic indicators based on "
        "basic structural checks. They do not establish "
        "compilation or behavioral correctness."
    )

    # ==================================================
    # INDIVIDUAL QUALITY RESULTS
    # ==================================================

    st.subheader("Individual File Quality")

    quality_rows = []

    for item in st.session_state.conversion_results:

        quality = item.get("quality")

        if not quality:
            continue

        quality_rows.append({
            "File": item.get("original_path"),
            "Status": item.get("status"),
            "Quality Score": quality.get("score", 0),
            "Source Functions": quality.get(
                "source_functions", 0
            ),
            "Output Functions": quality.get(
                "output_functions", 0
            ),
            "Source Classes": quality.get(
                "source_classes", 0
            ),
            "Output Classes": quality.get(
                "output_classes", 0
            ),
            "Length Ratio": quality.get(
                "length_ratio", 0
            ),
            "Context Used": item.get(
                "project_context_used", False
            )
        })

    if quality_rows:

        quality_df = pd.DataFrame(quality_rows)

        st.dataframe(
            quality_df,
            use_container_width=True
        )

        st.download_button(
            "Download Quality Report CSV",
            data=quality_df.to_csv(index=False),
            file_name="conversion_quality_report.csv",
            mime="text/csv"
        )

        st.subheader("Quality Warnings")

        warning_found = False

        for item in st.session_state.conversion_results:

            quality = item.get("quality")

            if not quality:
                continue

            warnings = quality.get("warnings", [])

            if warnings:

                warning_found = True

                with st.expander(
                    f"⚠️ {item['original_path']} "
                    f"— Score: {quality['score']}/100"
                ):

                    for warning in warnings:
                        st.warning(warning)

        if not warning_found:

            st.success(
                "No basic structural warnings detected."
            )

    else:

        st.info(
            "Quality information will appear after files "
            "have been successfully converted."
        )

    # ==================================================
    # 10. VALIDATION DASHBOARD
    # ==================================================

    st.divider()

    st.header("10. Code Validation Dashboard")

    validation_summary = (
        st.session_state.validation_summary or {}
    )

    v1, v2, v3 = st.columns(3)

    v1.metric(
        "Python Syntax Passed",
        validation_summary.get("syntax_valid", 0)
    )

    v2.metric(
        "Compilation Passed",
        validation_summary.get("compilation_passed", 0)
    )

    v3.metric(
        "Compilation Errors",
        validation_summary.get("compilation_errors", 0)
    )

    v4, v5, v6 = st.columns(3)

    v4.metric(
        "Compiler Unavailable",
        validation_summary.get("compiler_unavailable", 0)
    )

    v5.metric(
        "Validation Failed",
        validation_summary.get("validation_failed", 0)
    )

    v6.metric(
        "Skipped",
        validation_summary.get("skipped", 0)
    )

    project_validation = (
        st.session_state.project_validation_report or {}
    )
    project_summary = project_validation.get("summary", {})
    import_summary = project_summary.get("imports", {})
    dependency_summary = project_summary.get("dependencies", {})

    st.subheader("Project-Wide Validation Metrics")

    p1, p2, p3 = st.columns(3)
    p1.metric(
        "Project Status",
        project_summary.get("status", "Not run").replace("_", " ").title()
    )
    p2.metric(
        "Structure Errors",
        project_summary.get("structural_errors", 0)
    )
    p3.metric(
        "Import Errors Confirmed",
        import_summary.get("confirmed_missing", 0)
    )

    p4, p5, p6 = st.columns(3)
    p4.metric("Unresolved Imports", import_summary.get("unresolved", 0))
    p5.metric("Unmapped Dependencies", dependency_summary.get("unmapped", 0))
    p6.metric(
        "Manual Dependency Reviews",
        dependency_summary.get("manual_reviewable", 0)
    )

    st.caption(
        "Python files receive AST syntax checks. Rust, Java "
        "and C++ files use their respective compiler tools "
        "when installed."
    )

    # ==================================================
    # VALIDATION DETAILS
    # ==================================================

    st.subheader("Individual Validation Results")

    validation_rows = []

    for item in st.session_state.validation_results:

        validation_rows.append({
            "File": item.get("original_path"),
            "Target Language": item.get("target_language"),
            "Conversion Status": item.get("status"),
            "Validation Status": item.get(
                "validation_status", "Not validated"
            ),
            "Validation Message": item.get(
                "validation_message", ""
            )
        })

    if validation_rows:

        validation_df = pd.DataFrame(validation_rows)

        st.dataframe(
            validation_df,
            use_container_width=True
        )

        st.download_button(
            "Download Validation Report CSV",
            data=validation_df.to_csv(index=False),
            file_name="validation_report.csv",
            mime="text/csv"
        )

        st.subheader("Validation Details")

        for item in st.session_state.validation_results:

            validation_status = item.get(
                "validation_status", "Not validated"
            )

            with st.expander(
                f"{item.get('original_path')} — {validation_status}"
            ):

                st.write(
                    "**Status:**",
                    validation_status
                )

                st.code(
                    item.get(
                        "validation_message",
                        "No additional information."
                    )
                )

    else:

        st.info("No validation results available.")

    # ==================================================
    # PROJECT-WIDE VALIDATION DETAILS
    # ==================================================

    if project_validation:

        st.divider()
        st.subheader("Project-Wide Validation Report")

        project_errors = project_validation.get("errors", [])
        project_warnings = project_validation.get("warnings", [])

        if project_errors:
            st.error(f"{len(project_errors)} project validation error(s) found.")
            st.dataframe(
                pd.DataFrame(project_errors),
                use_container_width=True
            )
        else:
            st.success("No confirmed project structure or import errors found.")

        if project_warnings:
            st.warning(
                f"{len(project_warnings)} project validation warning(s) need review."
            )
            st.dataframe(
                pd.DataFrame(project_warnings),
                use_container_width=True
            )
        else:
            st.info("No project-level warnings were reported.")

        structure_report = project_validation.get("structure", {})
        st.markdown("**Structure checks**")
        structure_rows = (
            structure_report.get("errors", [])
            + structure_report.get("warnings", [])
        )
        if structure_rows:
            st.dataframe(
                pd.DataFrame(structure_rows),
                use_container_width=True
            )
        else:
            st.info("No structural issues detected.")

        st.markdown("**Import analysis**")
        import_rows = project_validation.get(
            "imports", {}
        ).get("imports", [])
        if import_rows:
            st.dataframe(
                pd.DataFrame(import_rows),
                use_container_width=True
            )
        else:
            st.info("No source imports were found.")

        st.markdown("**Dependency mapping review**")
        dependency_rows = project_validation.get(
            "dependencies", {}
        ).get("dependencies", [])
        if dependency_rows:
            st.dataframe(
                pd.DataFrame(dependency_rows),
                use_container_width=True
            )
        else:
            st.info("No dependency mappings were available for review.")

        generated_files = report.get("generated_files", [])
        if generated_files:
            st.markdown("**Generated Rust Project Files**")
            generated_rows = [
                {
                    "Path": item.get("path"),
                    "Kind": item.get("kind", "generated")
                }
                for item in generated_files
                if isinstance(item, dict)
            ]
            if generated_rows:
                st.dataframe(
                    pd.DataFrame(generated_rows),
                    use_container_width=True
                )

        graph_report = report.get("dependency_graph", {})
        if graph_report:
            st.markdown("**Python Dependency Graph**")
            g1, g2 = st.columns(2)
            g1.metric(
                "Internal Relationships",
                len(graph_report.get("internal_imports", []))
            )
            g2.metric(
                "Circular Dependency Groups",
                len(graph_report.get("circular_dependencies", []))
            )
            if graph_report.get("circular_dependencies"):
                st.warning(
                    "Circular Python module dependencies were detected. "
                    "Conversion order could not fully break these relationships."
                )

            test_suggestions = report.get("test_suggestions", [])
            if test_suggestions:
                st.markdown("**Safe Test Suggestions**")
                st.caption(
                    "Suggestions are not executed tests and do not establish behavior."
                )
                st.dataframe(
                    pd.DataFrame(test_suggestions),
                    use_container_width=True
                )

            manual_review = report.get("manual_review_checklist", [])
            if manual_review:
                st.markdown("**Manual Review Checklist**")
                st.dataframe(
                    pd.DataFrame(manual_review),
                    use_container_width=True
                )

            confidence = report.get("conversion_confidence", {})
            if confidence:
                st.metric(
                    "Heuristic Conversion Confidence",
                    f"{confidence.get('heuristic_score', 0)}%"
                )

            behavioral = report.get("behavioral_comparison", {})
            if behavioral:
                st.info(
                    behavioral.get(
                        "message",
                        "Behavioral comparison was not executed."
                    )
                )

        with st.expander("Complete Project Validation JSON"):
            st.json(project_validation)

    # ==================================================
    # 11. INDIVIDUAL FILE RESULTS
    # ==================================================

    st.header("11. Individual File Results")

    results_df = pd.DataFrame(
        st.session_state.conversion_results
    )

    display_columns = [
        column for column in [
            "original_path",
            "target_path",
            "status",
            "project_context_used",
            "related_files_count",
            "validation_status",
            "error"
        ]
        if column in results_df.columns
    ]

    st.dataframe(
        results_df[display_columns],
        use_container_width=True
    )

    failed_results = [
        item for item in st.session_state.conversion_results
        if item["status"] == "Conversion failed"
    ]

    if failed_results:

        with st.expander("View Conversion Errors"):

            for item in failed_results:

                st.error(item["original_path"])

                st.code(
                    item.get("error") or "Unknown error"
                )

    st.download_button(
        "Download Complete Conversion Report CSV",
        data=results_df.to_csv(index=False),
        file_name="conversion_report.csv",
        mime="text/csv"
    )


# ==================================================
# 12. PROJECT ZIP GENERATION
# ==================================================

if st.session_state.conversion_report:

    st.header("12. Generate Converted Project")

    st.write(
        "Package your project files, conversion results, "
        "quality report and validation information "
        "into a downloadable ZIP."
    )

    st.info(
        "Successfully converted files replace their originals. "
        "Failed, skipped and waiting files remain unchanged."
    )

    if st.button("Generate Project ZIP", type="primary"):

        try:

            zip_data = generate_project_zip(
                original_files=st.session_state.project_files,
                conversion_results=st.session_state.conversion_results,
                conversion_report=st.session_state.conversion_report
            )

            st.session_state.generated_project_zip = zip_data

            st.success(
                "Project ZIP generated successfully!"
            )

        except Exception as error:

            st.error(f"ZIP generation failed: {error}")

    if st.session_state.generated_project_zip:

        st.download_button(
            label="Download Converted Project ZIP",
            data=st.session_state.generated_project_zip,
            file_name="converted_project.zip",
            mime="application/zip",
            key="download_converted_project"
        )


# ==================================================
# FOOTER
# ==================================================

st.divider()

st.caption(
    "AI Multi-Language Project Converter | "
    "Development Version 1.1"
)
