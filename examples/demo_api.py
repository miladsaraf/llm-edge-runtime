import json
import urllib.request
req = urllib.request.Request("http://127.0.0.1:8787/v1/chat/completions", data=json.dumps({"model":"datanito-oss-1:1.5b-iq4_xs","temperature":0.2,"messages":[{"role":"user","content":"Explain OS headroom protection in 2 sentences."}]}).encode("utf-8"), headers={"Content-Type":"application/json"})
with urllib.request.urlopen(req, timeout=10) as resp:
    print(json.dumps(json.loads(resp.read().decode("utf-8")), indent=2))
