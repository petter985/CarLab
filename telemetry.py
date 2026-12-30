"""Project entry point for the portable telemetry helper."""
import runpy
from pathlib import Path

if __name__=='__main__':
    runpy.run_path(str(Path(__file__).parent/'plugins/carlab-video/skills/calibrate-carlab/scripts/telemetry.py'),run_name='__main__')
