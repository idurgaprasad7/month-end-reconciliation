"""Create the synthetic month, then reconcile it."""
import runpy
for step in ["src/01_make_data.py", "src/02_reconcile.py"]:
    print(f"\n### {step}")
    runpy.run_path(step, run_name="__main__")
