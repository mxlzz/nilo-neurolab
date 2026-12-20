"""Portable local demo entry. On Windows only, satisfy dormant POSIX measurement imports."""
import sys, types, runpy
try:
    import resource
except ModuleNotFoundError:
    # The delivery server never calls resource measurements. Do not fabricate any.
    module=types.ModuleType('resource')
    def unavailable(*args,**kwargs):raise RuntimeError('resource measurement unavailable on this platform')
    module.getrusage=unavailable
    sys.modules['resource']=module
if __name__=='__main__':
    if len(sys.argv)<2 or sys.argv[1]!='serve':
        raise SystemExit('Usage: python -m demos.ncu4d_local serve delivery')
    runpy.run_module('demos.ncu4d_demo',run_name='__main__')
