"""Compatibility launcher for the existing Streamlit Cloud deployment.

New deployments should use provider_finder.py. Keep this file until the
Streamlit app has been migrated to its new GitHub coordinates.
"""

from pathlib import Path
import runpy

runpy.run_path(str(Path(__file__).with_name("provider_finder.py")), run_name="__main__")
