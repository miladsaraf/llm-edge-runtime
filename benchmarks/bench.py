"""Measure gateway overhead (no model involved): idle RSS of the demo server and prompt-cache hit latency."""
import os
import statistics
import subprocess
import sys
import tempfile
import time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from llm_edge_runtime import MemoryStore, PromptCache, build_runtime_plan, detect_hardware
from llm_edge_runtime.runtime import generate_reply

hw = detect_hardware()
plan = build_runtime_plan(hw)
d = tempfile.mkdtemp()
cache = PromptCache(d + "/c.db")
mem = MemoryStore(d + "/m.db")
msg = [{"role": "user", "content": "What is the Blue Card threshold?"}]
generate_reply("demo", "m", msg, plan, temperature=0.2, cache=cache, memory_store=mem)
ts = []
for _ in range(500):
    t = time.perf_counter()
    r = generate_reply("demo", "m", msg, plan, temperature=0.2, cache=cache, memory_store=mem)
    ts.append((time.perf_counter() - t) * 1000)
assert r.cached
ts.sort()
print(f"cache hit ms: p50 {statistics.median(ts):.3f}  p95 {ts[int(.95*len(ts))]:.3f}  max {ts[-1]:.3f}")

env = dict(os.environ, PYTHONPATH=os.path.join(os.path.dirname(__file__), "..", "src"))
p = subprocess.Popen([sys.executable, "-m", "llm_edge_runtime.cli", "up", "--backend", "demo", "--port", "8798"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    time.sleep(2)
    for line in open(f"/proc/{p.pid}/status"):
        if line.startswith("VmRSS"):
            print("idle RSS:", line.split()[1], "kB")
except FileNotFoundError:
    print("idle RSS: /proc not available on this OS")
finally:
    p.terminate()
