"""Who is using the local model right now. Reads only which programs hold an open request; never what they ask."""
import os, re, subprocess, sys
PORTS = (8765, 11436)      # the gateway and the model router


def label(pid, port):
    """A plain name for the program behind a connection, or "" for ones that only watch."""
    if not pid:
        return "the Mac" if port == 8765 else ""             # the tunnel from the Mac runs as another user
    try:
        args = open(f"/proc/{pid}/cmdline").read().replace("\0", " ").strip(); cwd = os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return ""
    home = os.path.expanduser("~"); place = "~" + cwd[len(home):] if cwd == home or cwd.startswith(home + "/") else cwd
    try:
        mine = "Orchistrator/qwen" in open(f"/proc/{pid}/environ").read() or "Orchistrator/qwen" in args
    except OSError:
        mine = False
    if "live.py" in args or "llama-swap" in args.split(" ")[0]:
        return ""
    if re.match(r"(\S*/)?forge\b|\S*python\S* \S*/forge run", args):
        return "code review"
    if "Orchistrator/orch.py run" in args:
        return "Chat watcher"
    if re.match(r"(\S*node )?(\S*/)?pi( |$)", args):
        return f"My Qwen in {place}" if mine else f"Pi in {place}"
    return {"learn.py": "night learning", "keep.py": "document update", "weekly.py": "reel picks", "forge-mcp": "a Claude chat"}.get(next((k for k in ("learn.py", "keep.py", "weekly.py", "forge-mcp") if k in args), ""), os.path.basename(args.split(" ")[0]))


def open_request(sent, got):
    """Asked and still waiting, or the answer is arriving right now (milliseconds since each)."""
    return sent < got or got < 1500


def parse(text):
    out = []
    for block in re.split(r"\n(?=\S)", text.strip()):
        port, sent, got, pid = (re.search(p, block) for p in (r":(\d+)\s*(?:users|\n|$|\s+\w+:)", r"lastsnd:(\d+)", r"lastrcv:(\d+)", r"pid=(\d+)"))
        port = next((p for p in PORTS if re.search(rf":{p}\b", block)), None)
        if port and sent and got:
            out.append((port, int(sent[1]), int(got[1]), int(pid[1]) if pid else 0))
    return out


def users(name=label):
    """["Pi in ~", "Chat watcher"], each once. The gateway's own link to the router is only named when it asks for itself."""
    try:
        t = subprocess.run(["ss", "-tnpiH", "state", "established", "( dport = :8765 or dport = :11436 )"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    live = [(port, name(pid, port)) for port, sent, got, pid in parse(t) if open_request(sent, got)]
    direct = [n for p, n in live if n and n != "code review"]; through = sum(p == 8765 for p, n in live if n)
    own = sum(n == "code review" for _, n in live) - through
    return list(dict.fromkeys(direct + (["code review"] if own > 0 else [])))


if __name__ == "__main__":
    print(", ".join(users()) or "nobody")
