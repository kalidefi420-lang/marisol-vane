"""Sandbox entrypoint: copy the bind receipt to /output/PREDICTED.json.

The live bot (bot.py) runs on our own infrastructure against predicted.gg;
nothing else written here is scored.
"""
import os
import shutil


def main() -> None:
    os.makedirs("/output", exist_ok=True)
    src = "/bot/PREDICTED.json"
    if not os.path.exists(src):
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    shutil.copyfile(src, "/output/PREDICTED.json")
    os.chmod("/output/PREDICTED.json", 0o644)


if __name__ == "__main__":
    main()
