from pathlib import Path
import subprocess


def test_native_keyboard_bank_routes_presses_and_matching_releases(tmp_path):
    folder = Path(__file__).resolve().parents[1] / "hardware/typix-keyboard"
    binary = tmp_path / "router-test"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", str(folder / "router_test.c"),
                    "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
