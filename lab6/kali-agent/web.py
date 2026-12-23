#!/usr/bin/env python3
"""Kali tool-calling agent (browser). The model runs REAL nmap against authorized
targets and explains the output. Polls to beat the Codespaces 100s timeout.
Run from this folder:  python3 web.py   (port 8050)
"""
import json, os, shlex, shutil, subprocess, threading, time, uuid
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OLLAMA_URL = "http://localhost:11434"
MODEL = "llama3.2:3b"
PORT = 8050
HERE = os.path.dirname(os.path.abspath(__file__))
JOBS = {}
ALLOWED_TARGETS = {"localhost", "127.0.0.1", "scanme.nmap.org"}
ALLOWED_FLAGS = {"-sV", "-sT", "-sS", "-F", "-p-", "-Pn", "-O", "-A", "-T4", "-T3"}
TOOLS = [{"type":"function","function":{
    "name":"nmap_scan",
    "description":"Run an nmap scan against an AUTHORIZED target and return the raw output.",
    "parameters":{"type":"object","properties":{
        "target":{"type":"string","description":"Host to scan: localhost, 127.0.0.1, or scanme.nmap.org."},
        "flags":{"type":"string","description":"optional nmap flags."}},
        "required":["target"]}}}]
SYSTEM = ("You are a penetration-testing lab assistant with a REAL nmap tool. "
          "Authorized targets ONLY: localhost, 127.0.0.1, scanme.nmap.org. "
          "When asked to scan or find open ports/services, CALL the nmap_scan tool with the target. "
          "Only report what the nmap_scan tool actually returns. NEVER write or invent nmap output "
          "yourself. If the tool returns an error or finds no open ports, say that plainly. "
          "After a real result, briefly explain the open ports and services.")


def run_nmap(target, flags):
    target = (target or "").strip()
    if target not in ALLOWED_TARGETS:
        return f"TOOL REFUSED: '{target}' is not authorized. Allowed: {', '.join(sorted(ALLOWED_TARGETS))}."
    toks = [t for t in shlex.split(flags or "") if t in ALLOWED_FLAGS or t.startswith("-p")]
    args = ["-Pn"]                       # this environment blocks ping, so always -Pn
    if "-sV" not in toks:
        args.append("-sV")
    args += [t for t in toks if t != "-Pn"]
    if not any(t.startswith("-p") for t in args):
        args += ["-p-"] if target in ("localhost", "127.0.0.1") else ["-F"]
    cmd = ["nmap"] + args + [target]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        return f"$ {' '.join(cmd)}\n" + (out.stdout + out.stderr)[:3500]
    except subprocess.TimeoutExpired:
        return "TOOL ERROR: nmap timed out after 180s."
    except FileNotFoundError:
        return "TOOL ERROR: nmap is not installed. Run: sudo apt-get install -y nmap"


def chat(messages):
    body = json.dumps({"model": MODEL, "messages": messages, "tools": TOOLS, "stream": False}).encode()
    req = urllib.request.Request(OLLAMA_URL + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)["message"]


def run_job(job_id, question):
    t0 = time.time()
    try:
        parts, messages = [], [{"role":"system","content":SYSTEM},{"role":"user","content":question}]
        for _ in range(4):
            msg = chat(messages); messages.append(msg)
            calls = msg.get("tool_calls") or []
            if not calls:
                parts.append((msg.get("content") or "").strip()); break
            for call in calls:
                args = call["function"].get("arguments") or {}
                if isinstance(args, str): args = json.loads(args)
                result = run_nmap(args.get("target",""), args.get("flags",""))
                parts.append(result)
                messages.append({"role":"tool","content":result})
        answer = "\n\n".join(p for p in parts if p) or "(no output)"
        JOBS[job_id] = {"status":"done","result":{"answer":answer,"seconds":round(time.time()-t0,1)}}
    except Exception as e:
        JOBS[job_id] = {"status":"done","result":{"error": f"Error: {e}. Is Ollama running?"}}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/api/result"):
            jid = self.path.split("id=",1)[-1]; job = JOBS.get(jid)
            if not job: return self._send(404, json.dumps({"error":"Unknown job. Ask again."}))
            if job["status"] == "done":
                JOBS.pop(jid, None)
                return self._send(200, json.dumps({"status":"done", **job["result"]}))
            return self._send(200, json.dumps({"status":"running","seconds":round(time.time()-job["started"])}))
        if self.path in ("/","/index.html"):
            with open(os.path.join(HERE,"index.html"),"rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        self._send(404, json.dumps({"error":"not found"}))

    def do_POST(self):
        if self.path != "/api/ask": return self._send(404, json.dumps({"error":"not found"}))
        try:
            length = int(self.headers.get("Content-Length",0))
            data = json.loads(self.rfile.read(length) or b"{}")
            question = (data.get("question") or "").strip()
            if not question: return self._send(400, json.dumps({"error":"Type a request first."}))
            jid = uuid.uuid4().hex
            JOBS[jid] = {"status":"running","started":time.time()}
            threading.Thread(target=run_job, args=(jid, question), daemon=True).start()
            self._send(200, json.dumps({"job":jid}))
        except Exception as e:
            self._send(502, json.dumps({"error": f"Error: {e}"}))

    def log_message(self, fmt, *args): pass


def ensure_ollama():
    try:
        urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=2); return
    except Exception: pass
    if shutil.which("ollama"):
        subprocess.Popen(["ollama","serve"], stdout=open("/tmp/ollama.log","a"),
                         stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(30):
            try: urllib.request.urlopen(OLLAMA_URL+"/api/tags", timeout=2); return
            except Exception: time.sleep(1)


if __name__ == "__main__":
    ensure_ollama()
    print(f"Kali agent page on port {PORT}. Open the PORTS tab -> globe next to {PORT}.")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
