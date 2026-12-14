# Jarvis

Jarvis is a local macOS assistant with a Python runtime and a separate desktop client. Read [setup and run](README.md) first. Use Python 3.11 or newer, create a virtual environment with `python3 -m venv .venv`, activate it, and install `pip install -e ".[dev]"`. From the root run `pytest` before starting the local runtime with `python -m jarvis`.

Use the documented optional extras only for the features being tested. Keep provider credentials local. Use a scratch workspace and test fixtures for tools that can affect files, accounts or external systems.
