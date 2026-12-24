"""How full a Pi or Qwen chat is, counted the way the chat itself counts it, from its log.

The rule (Pi, core/compaction): the total of the last answer that finished, plus one token for every four letters
that came after it. After the chat was shortened the size is not known until the next answer. When you went back to an
earlier point, only the branch you are on counts. The monitor and the work map both use this file, so they agree."""
import json
import os

IMAGE = 4800                # letters one picture counts for


def _letters(content):
    if isinstance(content, str):
        return len(content)
    n = 0
    for b in content or []:
        if b.get("type") == "text":
            n += len(b.get("text") or "")
        elif b.get("type") == "image":
            n += IMAGE
    return n


def _size(m):
    role, n = m.get("role"), 0
    if role == "assistant":
        for b in m.get("content") or []:
            kind = b.get("type")
            if kind in ("text", "thinking"):
                n += len(b.get(kind) or "")
            elif kind == "toolCall":
                n += len(b.get("name") or "") + len(json.dumps(b.get("arguments"), ensure_ascii=False, separators=(",", ":")))
    elif role == "bashExecution":
        n = 0 if m.get("excludeFromContext") else len(m.get("command") or "") + len(m.get("output") or "")
    elif role in ("branchSummary", "compactionSummary"):
        n = len(m.get("summary") or "")
    else:
        n = _letters(m.get("content"))
        if role == "system":
            n += sum(len(s) for s in (m.get("sections") or {}).values() if isinstance(s, str))
            if m.get("toolsAdded"):
                n += len(json.dumps(m["toolsAdded"], ensure_ascii=False, separators=(",", ":")))
    return -(-n // 4)


def total(usage):
    u = usage or {}
    return int(u.get("totalTokens") or 0) or sum(int(u.get(k) or 0) for k in ("input", "output", "cacheRead", "cacheWrite"))


class Meter:
    """Feed it the log's records in order. `tokens` is the size now, or None when it is not known."""

    def __init__(self):
        self.tokens, self.at = 0, {}

    def feed(self, r):
        kind, parent = r.get("type"), r.get("parentId")
        if kind == "session":
            return
        now = self.at.get(parent, self.tokens) if parent or not r.get("id") else 0
        m = r.get("message") or {}
        if kind == "compaction":
            now = None
        elif kind == "message":
            if m.get("role") == "assistant" and m.get("stopReason") not in ("aborted", "error") and total(m.get("usage")):
                now = total(m["usage"])
            elif now is not None:
                now += _size(m)
        elif kind == "custom_message" and now is not None:
            now += -(-_letters(r.get("content")) // 4)
        elif kind == "branch_summary" and now is not None:
            now += -(-len(r.get("summary") or "") // 4)
        self.tokens = now
        if r.get("id"):
            self.at[r["id"]] = now


def live(path):
    """The size while an answer is being written, from the note My Qwen keeps beside its chats, or 0."""
    try:
        for name in os.listdir(state := os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(str(path)))), "state")):
            if name.startswith("live-") and os.path.exists("/proc/" + name[5:]):
                with open(os.path.join(state, name)) as f:
                    d = json.load(f)
                if d.get("file") == str(path):
                    return int(d["tokens"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return 0


class File:
    """The size of one chat file. Reads only what was added since the last look."""

    def __init__(self, path):
        self.path, self.pos, self.meter = str(path), 0, Meter()

    def read(self):
        done = self._read()
        now = live(self.path)
        return max(done or 0, now) if now else done

    def _read(self):
        try:
            if os.path.getsize(self.path) < self.pos:
                self.pos, self.meter = 0, Meter()
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            return self.meter.tokens
        end = data.rfind(b"\n") + 1
        self.pos += end
        for line in data[:end].splitlines():
            try:
                self.meter.feed(json.loads(line))
            except (ValueError, AttributeError, TypeError):
                pass
        return self.meter.tokens
