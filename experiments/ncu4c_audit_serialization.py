"""NC-U4-C audit output recovery only; no change to frozen arithmetic or raw data."""
import json
import runpy
from pathlib import Path
import numpy as np
_original = json.JSONEncoder.default
def default(self, value):
    if isinstance(value, np.generic):
        return value.item()
    return _original(self, value)
json.JSONEncoder.default = default
if __name__ == '__main__':
    runpy.run_path(str(Path(__file__).with_name('ncu4c_audit.py')), run_name='__main__')
