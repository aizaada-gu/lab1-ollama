#!/usr/bin/env python3
"""MCP-style Kali tool-calling agent.
The LLM (via Ollama) is given a real nmap tool. When it decides to scan, this
script runs REAL nmap against an AUTHORIZED target and feeds the output back.
Authorized test targets only. Same idea as an MCP Kali server, runnable in Codespaces.

Run:  python3 kali_agent.py "scan scanme.nmap.org for open ports and services"
"""
import json, shlex, subprocess, sys, urllib.request

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "llama3.2:3b"

# Rules of engagement: only these targets may be scanned.
ALLOWED_TARGETS = {"scanme.nmap.org", "127.0.0.1", "localhost"}
ALLOWED_FLAGS = {"-sV", "-sT", "-sS", "-F", "-p-", "-Pn", "-O", "-A", "-T4", "-T3"}

TOOLS = [{
    "type": "function",
    "function": {
        "name": "nmap_scan",
        "description": "Run an nmap scan against an AUTHORIZED target and return the raw output.",
        "parameters": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Hostname or IP to scan. Must be authorized."},
                "flags": {"type": "string", "description": "nmap flags, e.g. '-sV -F'. Keep it light."}
            },
            "required": ["target"]
        }
    }
}]

SYSTEM = (
    "You are a penetration-testing lab assistant with access to a real nmap tool. "
    "You may ONLY scan authorized targets: scanme.nmap.org, 127.0.0.1, or localhost. "
    "When the user asks to scan or find open ports/services, CALL the nmap_scan tool "
    "with the target and sensible flags (for example -sV -F). After you get the results, "
    "explain them: which ports are open, the services/versions, and what a tester checks next. Be concise."
)


def run_nmap(target, flags):
    target = (target or "").strip()
    if target not in ALLOWED_TARGETS:
        return f"REFUSED: '{target}' is not authorized. Allowed: {', '.join(sorted(ALLOWED_TARGETS))}."
    safe = [t for t in shlex.split(flags or "-sV -F") if t in ALLOWED_FLAGS] or ["-sV", "-F"]
    cmd = ["nmap"] + safe + [target]
    print(f"\n[ nmap running ]  {' '.join(cmd)}\n")
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        return (out.stdout + out.stderr)[:4000]
    except subprocess.TimeoutExpired:
        return "nmap timed out after 180s."
    except FileNotFoundError:
        return "nmap is not installed. Run: sudo apt-get install -y nmap"


def chat(messages):
    body = json.dumps({"model": MODEL, "messages": messages, "tools": TOOLS, "stream": False}).encode()
    req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)["message"]


def main():
    question = " ".join(sys.argv[1:]) or "Scan scanme.nmap.org for open ports and service versions, then explain the results."
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    print(f"\nUser: {question}")
    for _ in range(4):
        msg = chat(messages)
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            print("\nAssistant:\n" + (msg.get("content") or "").strip() + "\n")
            return
        for call in calls:
            args = call["function"].get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
            result = run_nmap(args.get("target", ""), args.get("flags", ""))
            print(result)
            messages.append({"role": "tool", "content": result})
    print("\n(stopped after several tool rounds)")


if __name__ == "__main__":
    main()
