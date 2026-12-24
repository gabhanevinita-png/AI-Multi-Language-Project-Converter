
from converter.translator import convert_code

python_code = """
def add(a, b):
    return a + b
"""

print("TESTING PYTHON TO RUST CONVERSION")

try:
    result = convert_code(
        python_code,
        "Python",
        "Rust"
    )

    print("\nCONVERSION SUCCESSFUL!")
    print("\nGenerated Rust code:\n")
    print(result)

    if "```" in result:
        print("\nWARNING: Markdown fences still present.")
    else:
        print("\nPASS: Clean source code output.")

except Exception as error:
    print("\nCONVERSION FAILED:")
    print(error)
