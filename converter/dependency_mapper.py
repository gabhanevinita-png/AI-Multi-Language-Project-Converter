
# ==================================================
# DEPENDENCY MAPPING ENGINE
# ==================================================

DEPENDENCY_MAP = {

    # PYTHON TO RUST
    ("Python", "Rust"): {
        "numpy": "ndarray",
        "pandas": "polars",
        "requests": "reqwest",
        "flask": "actix-web",
        "fastapi": "axum",
        "pytest": "cargo test",
        "sqlalchemy": "sqlx",
        "matplotlib": "plotters"
    },

    # RUST TO PYTHON
    ("Rust", "Python"): {
        "ndarray": "numpy",
        "polars": "pandas",
        "reqwest": "requests",
        "actix-web": "flask",
        "axum": "fastapi",
        "sqlx": "sqlalchemy",
        "plotters": "matplotlib"
    },

    # PYTHON TO JAVA
    ("Python", "Java"): {
        "numpy": "ND4J",
        "pandas": "Tablesaw",
        "requests": "OkHttp",
        "flask": "Spring Boot",
        "fastapi": "Spring Boot",
        "sqlalchemy": "Hibernate",
        "matplotlib": "JFreeChart"
    },

    # JAVA TO PYTHON
    ("Java", "Python"): {
        "ND4J": "numpy",
        "Tablesaw": "pandas",
        "OkHttp": "requests",
        "Spring Boot": "FastAPI",
        "Hibernate": "SQLAlchemy",
        "JFreeChart": "matplotlib"
    },

    # PYTHON TO C++
    ("Python", "C++"): {
        "numpy": "Eigen",
        "pandas": "DataFrame",
        "requests": "libcurl",
        "flask": "Drogon",
        "fastapi": "Drogon",
        "sqlalchemy": "ODB",
        "matplotlib": "matplotlib-cpp"
    },

    # C++ TO PYTHON
    ("C++", "Python"): {
        "Eigen": "numpy",
        "DataFrame": "pandas",
        "libcurl": "requests",
        "Drogon": "FastAPI",
        "ODB": "SQLAlchemy",
        "matplotlib-cpp": "matplotlib"
    },

    # RUST TO JAVA
    ("Rust", "Java"): {
        "serde": "Jackson",
        "tokio": "CompletableFuture",
        "reqwest": "OkHttp",
        "sqlx": "JDBC",
        "axum": "Spring Boot"
    },

    # JAVA TO RUST
    ("Java", "Rust"): {
        "Jackson": "serde",
        "OkHttp": "reqwest",
        "JDBC": "sqlx",
        "Spring Boot": "axum"
    },

    # RUST TO C++
    ("Rust", "C++"): {
        "serde": "nlohmann/json",
        "tokio": "Boost.Asio",
        "reqwest": "libcurl",
        "ndarray": "Eigen"
    },

    # C++ TO RUST
    ("C++", "Rust"): {
        "nlohmann/json": "serde",
        "Boost.Asio": "tokio",
        "libcurl": "reqwest",
        "Eigen": "ndarray"
    },

    # JAVA TO C++
    ("Java", "C++"): {
        "Jackson": "nlohmann/json",
        "OkHttp": "libcurl",
        "Spring Boot": "Drogon",
        "JFreeChart": "matplotlib-cpp"
    },

    # C++ TO JAVA
    ("C++", "Java"): {
        "nlohmann/json": "Jackson",
        "libcurl": "OkHttp",
        "Drogon": "Spring Boot",
        "matplotlib-cpp": "JFreeChart"
    }
}


def map_dependencies(dependencies, source_language, target_language):

    mapping = DEPENDENCY_MAP.get(
        (source_language, target_language),
        {}
    )

    results = []

    for dependency in dependencies:

        source_name = dependency["dependency"]

        target_name = mapping.get(source_name)

        if target_name:

            status = "Equivalent candidate found"

        else:

            target_name = "Manual review required"
            status = "No mapping available"

        results.append({
            "source_dependency": source_name,
            "target_dependency": target_name,
            "status": status,
            "source_file": dependency["file"]
        })

    return results
