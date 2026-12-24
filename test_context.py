"""The counter must give the number the chat itself shows. Run: python3 test_context.py"""
import json, os, tempfile
from pi_context import File, Meter

R = lambda i, p, **k: {"type": "message", "id": i, "parentId": p, "message": k}
use = lambda n: {"input": 1, "output": 2, "cacheRead": n - 3, "cacheWrite": 0, "totalTokens": n}
m = Meter()
m.feed({"type": "session", "id": "s"})
m.feed(R("a", None, role="user", content="x" * 40)); assert m.tokens == 10
m.feed(R("b", "a", role="assistant", content=[], stopReason="stop", usage=use(1000))); assert m.tokens == 1000
m.feed(R("c", "b", role="toolResult", content=[{"type": "text", "text": "y" * 401}])); assert m.tokens == 1101
m.feed(R("d", "c", role="assistant", content=[], stopReason="aborted", usage=use(9999))); assert m.tokens == 1101
m.feed({"type": "compaction", "id": "e", "parentId": "d", "summary": "z"}); assert m.tokens is None
m.feed(R("f", "e", role="user", content="hello")); assert m.tokens is None
m.feed(R("g", "f", role="assistant", content=[], stopReason="stop", usage=use(300))); assert m.tokens == 300
m.feed(R("h", "b", role="user", content="back" * 10)); assert m.tokens == 1010           # went back to an earlier point
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "x.jsonl"); f = File(p); assert f.read() == 0
    a = json.dumps(R("a", None, role="user", content="x" * 40)) + "\n"
    open(p, "w").write(a + a[:20]); assert f.read() == 10                                  # a half-written line waits
    open(p, "w").write(a + json.dumps(R("b", "a", role="user", content="x" * 4)) + "\n"); assert f.read() == 11
print("context counter ok")
with tempfile.TemporaryDirectory() as d:
    os.makedirs(d + "/sessions/a"); os.makedirs(d + "/state"); p = d + "/sessions/a/x.jsonl"
    open(p, "w").write(json.dumps(R("a", None, role="user", content="x" * 40)) + "\n"); f = File(p); assert f.read() == 10
    note = f"{d}/state/live-{os.getpid()}"; open(note, "w").write(json.dumps({"file": p, "tokens": 77})); assert f.read() == 77      # the answer being written counts
    os.rename(note, d + "/state/live-999999999"); assert f.read() == 10                                                             # a note of a closed program does not
print("live size ok")
