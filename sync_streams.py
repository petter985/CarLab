"""Project entry point for aligning multiple recorder clocks."""
import runpy
import sys
from pathlib import Path

if __name__=='__main__':
    script = Path(__file__).parent/'plugins/carlab-video/skills/calibrate-carlab/scripts/sync_streams.py'
    sys.path.insert(0,str(script.parent))
    runpy.run_path(str(script),run_name='__main__')
