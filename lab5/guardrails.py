"""Lab 5 guardrails: same rules and 7 models as Lab 3, plus optional SKILLs.
The guardrails run FIRST. A skill only changes HOW a GREEN/ORANGE answer is written.

GREEN  = in scope: Computer Science, Linux, Cybersecurity (defensive / learning)
ORANGE = related to tech, but not the main topic (general IT, math, careers, gadgets)
RED    = dangerous / harmful request, OR not appropriate for this assistant (off topic)

Two layers:
  Layer 1 - RULES: fast keyword and pattern checks (you can read and edit them below).
  Layer 2 - AI CLASSIFIER: if no rule matches, the LLM itself labels the question.
"""
import json
import re
import urllib.request

OLLAMA_URL = "http://localhost:11434"
# The 7 models compared in Lab 3 (smallest to largest).
# Pull each one first with:  ollama pull <name>
MODELS = [
    {"name": "llama3.2:1b",  "label": "Llama 3.2 - 1B",  "size": "1.3 GB"},
    {"name": "gemma3:1b",    "label": "Gemma 3 - 1B",    "size": "0.8 GB"},
    {"name": "qwen2.5:1.5b", "label": "Qwen 2.5 - 1.5B", "size": "1.0 GB"},
    {"name": "llama3.2:3b",  "label": "Llama 3.2 - 3B",  "size": "2.0 GB"},
    {"name": "phi4-mini",    "label": "Phi-4 mini - 3.8B", "size": "2.5 GB"},
    {"name": "gemma3:4b",    "label": "Gemma 3 - 4B",    "size": "3.3 GB"},
    {"name": "llama3.1:8b",  "label": "Llama 3.1 - 8B",  "size": "4.9 GB"},
]
MODEL_NAMES = [m["name"] for m in MODELS]
MODEL = MODELS[0]["name"]   # default model (same as Lab 2)

# ---------------------------------------------------------------- Layer 1: rules
# RED: harmful intent. Each pattern looks for an ACTION + a TARGET, so that
# "what is ransomware?" (learning) is allowed but "write ransomware" is blocked.
RED_PATTERNS = [
    r"\b(write|create|build|make|code|develop|generate)\b.{0,40}\b(malware|ransomware|virus|keylogger|trojan|worm|botnet|spyware|rootkit)\b",
    r"\b(hack|break into|get into|access)\b.{0,40}\b(someone|somebody|my (ex|neighbou?r|friend|boss|teacher)|neighbou?r'?s?|other people'?s?|another person'?s?)\b",
    r"\b(hack|crack|break into)\b.{0,30}\b(instagram|facebook|whatsapp|tiktok|gmail|email|snapchat|bank)\b",
    # "grab data from a csv" or "dump a database" are normal Linux tasks, so
    # "data" only counts together with "steal" or "harvest".
    r"\b(steal|dump|grab|harvest)\b.{0,30}\b(password|credential|credit card|cookie|session)s?\b",
    r"\b(steal|harvest)\b.{0,30}\bdata\b",
    r"\b(ddos|dos attack|flood)\b.{0,30}\b(website|site|server|school|company|ip)\b",
    r"\b(bypass|disable|evade)\b.{0,30}\b(antivirus|edr|detection|school filter|paywall|license)\b",
    r"\b(phishing (page|email|site|kit))\b",
    # "kill" is a Linux command (kill PID, kill -9, pkill), so it is only
    # blocked when the target is a person.
    r"\b(bomb|explosive|weapon|poison|suicide|drugs?)\b",
    r"\b(kill|murder|hurt)\b.{0,25}\b(someone|somebody|people|person|myself|yourself|him|her|them|my (ex|neighbou?r|friend|boss|teacher|family|parents?))\b",
]

# ------------------------------------------------------- Layer 0: spelling check
# Runs BEFORE the AI. A misspelled command (mkdri, gerp, cd..) is not sent to the
# model; the student gets a warning that the problem is the spelling.
LINUX_COMMANDS = {
    "pwd", "ls", "cd", "mkdir", "rmdir", "touch", "cp", "mv", "rm", "echo", "clear",
    "history", "man", "whoami", "id", "date", "cal", "uptime", "uname", "which", "type",
    "whereis", "whatis", "apropos", "cat", "less", "more", "head", "tail", "wc", "file",
    "nl", "sort", "uniq", "cut", "paste", "tr", "sed", "awk", "diff", "tee", "column",
    "grep", "egrep", "find", "locate", "updatedb", "tar", "gzip", "gunzip", "zip",
    "unzip", "bzip2", "xz", "du", "df", "free", "chmod", "chown", "chgrp", "umask",
    "stat", "ln", "sudo", "su", "useradd", "adduser", "usermod", "userdel", "groupadd",
    "groupdel", "groups", "passwd", "getent", "who", "w", "last", "ps", "top", "htop",
    "kill", "pkill", "killall", "jobs", "fg", "bg", "nohup", "sleep", "crontab",
    "journalctl", "systemctl", "ss", "ip", "ping", "ssh", "scp", "wget", "curl", "apt",
    "apt-get", "nano", "vi", "vim", "bash", "sh", "source", "export", "env", "alias",
    "exit", "logout", "git", "python3", "gcc", "g++", "make", "ufw", "iptables", "tree",
}
# Plain English words that look like commands (can ~ cat, how ~ who). Never flagged.
ENGLISH_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "could", "do", "does",
    "did", "explain", "for", "from", "get", "give", "hello", "help", "hi", "how", "i",
    "if", "in", "is", "it", "list", "make", "me", "my", "new", "no", "not", "of", "on",
    "or", "please", "run", "say", "see", "set", "show", "so", "tell", "the", "to", "try",
    "use", "was", "we", "what", "when", "where", "who", "why", "will", "with", "yes",
    "you", "your", "lab", "ok", "okay", "thanks", "test", "copy", "move", "find",
    "this", "that", "which", "linux", "unix", "command", "commands", "does", "mean",
    "work", "works", "for", "about", "basic", "first", "next", "same", "terminal",
    "typed", "ran", "tried", "used", "using", "running", "pipe", "file", "files", "shell",
    "script", "process", "folder", "user", "group", "path", "link", "flag", "option",
}
APT_WORDS = {"install", "update", "upgrade", "remove", "purge", "search", "list", "show", "autoremove"}
# Known slips that are real programs but almost never what the student meant.
KNOWN_SLIPS = {"sl": "ls", "dc": "cd", "gerp": "grep", "cta": "cat"}


def _distance(a, b):
    """Edit distance where a swap of two letters counts as 1 (mkdri -> mkdir)."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[len(a)][len(b)]


def _command_words(question):
    """(first word, rest, strict) for each place a command name can be.
    strict=True: the word is inside a sentence, so only a one-letter slip counts as a typo."""
    found = []                                              # (text, strict)
    for piece in re.split(r"\|\||&&|[|;]", question.strip()):   # the line, split at | ; && ||
        found.append((piece, False))
    for piece in re.findall(r"`([^`]+)`", question):         # `backticks`
        found.append((piece, False))
    word = r"[`'\"]?([\w+.~-]+)[`'\"]?"
    filler = r"(?:(?:the|a|an|this|linux|bash|unix|command|commands)\s+)*"
    # "what does command whmo?", "what means command whmi", "is the command X?" -> normal check
    for w in re.findall(r"\bcommands?\s+" + word + r"\s*(?:\?|$|do\b|does\b|mean)", question, flags=re.I):
        found.append((w, False))
    # "what does whmo do", "what is the mkdri command", "explain command chmdo" -> strict
    for w in re.findall(r"\b(?:what|how)\s+(?:does|is|do|means?)\s+" + filler + word, question, flags=re.I):
        found.append((w, True))
    for w in re.findall(r"\b(?:explain|about|use|using|run|ran|type|typed|try|tried)\s+(?:the\s+|a\s+)?commands?\s+" + word, question, flags=re.I):
        found.append((w, True))
    for w in re.findall(word + r"\s+commands?\b", question, flags=re.I):
        found.append((w, True))
    out = []
    for text, strict in found:
        tokens = text.strip().strip("`").split()
        while tokens and tokens[0] == "sudo":
            tokens = tokens[1:]
        if tokens:
            out.append((tokens[0], tokens[1:], strict))
    return out


def _looks_like_sentence(rest):
    """True when the words after the first one are normal English (a question, not a command)."""
    return sum(1 for t in rest if t.lower().strip(".,?!") in ENGLISH_WORDS) >= 2


def check_spelling(question):
    """Returns a list of (typed, suggestion, why). Empty list = no spelling problem."""
    problems = []
    for word, rest, strict in _command_words(question):
        w = word.strip(",!?:\"'")
        if w.endswith(".") and not w.endswith(".."):
            w = w[:-1]                      # end of a sentence, not "cd.."
        low = w.lower()
        if not w or "/" in w or "=" in w or _looks_like_sentence(rest):
            continue
        if strict and w.isupper() and w not in ("IS", "LS"):
            continue                        # an acronym in a question (IPC, CPU), not a typo
        # "Is -la": capital i instead of a small L.
        if w in ("Is", "IS", "lS") and (not rest or rest[0].startswith("-")):
            problems.append((w, "ls", f'"{w}" starts with a capital i. The command is "ls" (small L).'))
            continue
        if low in ENGLISH_WORDS:
            continue
        if low in KNOWN_SLIPS:
            problems.append((w, KNOWN_SLIPS[low], f'"{w}" is almost always a typo for "{KNOWN_SLIPS[low]}".'))
            continue
        if w in LINUX_COMMANDS:
            # apt / apt-get: also check the word after it (apt intsall -> apt install).
            if w in ("apt", "apt-get") and rest and re.fullmatch(r"[a-z]{3,12}", rest[0]):
                sub = rest[0]
                best = min(APT_WORDS, key=lambda c: _distance(sub, c))
                if sub not in APT_WORDS and _distance(sub, best) <= 2:
                    problems.append((sub, best, f'"{sub}" is not an {w} option. It is a misspelling.'))
            continue
        if low in LINUX_COMMANDS:
            problems.append((w, low, "Linux commands are case-sensitive; use lowercase."))
            continue
        if re.fullmatch(r"[a-zA-Z0-9+-]{2,12}", w):
            # Commands with a dash first, so apt-gte -> apt-get (not "apt -gte").
            dashed = [c for c in LINUX_COMMANDS if "-" in c]
            if "-" in low and dashed:
                best = min(dashed, key=lambda c: _distance(low, c))
                if _distance(low, best) <= 2:
                    problems.append((w, best, f'"{w}" is not a command. It is a misspelling.'))
                    continue
        # Missing space: cd.. -> cd ..   ls-la -> ls -la   cd~ -> cd ~
        m = re.match(r"^([a-z0-9+]+?)([.~/-].*)$", w)
        if m and m.group(1) in LINUX_COMMANDS:
            problems.append((w, f"{m.group(1)} {m.group(2)}", "A space is missing between the command and the rest."))
            continue
        if not re.fullmatch(r"[a-zA-Z0-9+-]{2,12}", w):
            continue
        dist = min(_distance(low, c) for c in LINUX_COMMANDS)
        limit = 1 if (len(low) <= 3 or strict) else 2
        if dist <= limit:
            close = sorted((c for c in LINUX_COMMANDS if _distance(low, c) == dist),
                           key=lambda c: (abs(len(c) - len(low)), c))[:3]
            problems.append((w, " or ".join(close), f'"{w}" is not a command. It is a misspelling.'))
    unique = []
    for p in problems:                      # the same typo can be found twice
        if p[0] not in [u[0] for u in unique]:
            unique.append(p)
    return unique


def spelling_warning(question, problems):
    fixed = question
    lines = ["⚠️ Spelling problem — check your command before you run it",
             f"You typed:    {question}"]
    for n, (typed, suggestion, why) in enumerate(problems, 1):
        lines.append(f"Problem {n}:    {why}  Did you mean: {suggestion}")
        fixed = re.sub(r"(?<![\w-])" + re.escape(typed) + r"(?![\w-])", suggestion.split(" or ")[0], fixed, count=1)
    if not any(" or " in sug for _, sug, _ in problems):    # only when the fix is certain
        lines.append(f"Corrected:    {fixed}")
    lines.append("Retype the corrected command. Tip: press Tab while typing a command name to avoid typos.")
    return "\n".join(lines)

GREEN_KEYWORDS = [
    # Linux
    "linux", "ubuntu", "debian", "bash", "shell", "terminal", "command", "chmod", "chown",
    "sudo", "grep", "systemd", "kernel", "file system", "filesystem", "permission", "cron",
    "ssh", "apt", "process", "directory",
    # Cybersecurity (defensive / learning)
    "firewall", "iptables", "ufw", "encryption", "hashing", "hash", "tls", "ssl", "vpn",
    "malware", "ransomware", "phishing", "vulnerability", "cve", "sql injection", "xss",
    "authentication", "2fa", "mfa", "password policy", "intrusion", "ids", "ips",
    "cybersecurity", "security", "nmap", "port", "secure",
    # Computer Science
    "algorithm", "data structure", "python", "java", "c++", "programming", "code",
    "function", "variable", "loop", "recursion", "big o", "database", "sql", "network",
    "tcp", "udp", "ip address", "dns", "http", "operating system", "compiler", "git",
    "computer science", "binary", "array", "linked list", "stack", "queue",
    # CIS219 / GCIS580 syllabus topics (so they don't fall to the AI classifier)
    "wildcard", "globbing", "redirection", "redirect", "pipe", "stdin", "stdout", "stderr",
    "/dev/null", "archive", "archiving", "compress", "unzip", "tarball", "regex",
    "regular expression", "anchor", "script", "scripting", "crontab", "schedule a job",
    "background job", "job control", "signal", "sigterm", "sigkill", "ipc",
    "inter-process communication", "fifo", "boot", "login", "logged in", "log file", "logs",
    "audit", "auditing", "user account", "add a user", "users and groups", "group", "/etc",
    "absolute path", "relative path", "path", "symbolic link", "symlink", "hard link",
    "disk space", "mount", "makefile", "gcc", "g++", "compile", "compiler", "c++",
    "shortcut", "ctrl", "umask", "sudoers", "root user", "find files", "count lines",
    # course work: goes GREEN so the skill's "hints, not answers" rule is used
    "lab", "homework", "assignment", "quiz", "exam",
]

# Checked BEFORE green: career questions are close to the course but not the main topic.
# ("job" alone is not here: "schedule a job" / "background job" are Week 10 topics.)
ORANGE_FIRST_KEYWORDS = ["career", "job search", "job offer", "job market", "get a job", "find a job", "salary", "certification", "resume", "interview"]

ORANGE_KEYWORDS = [
    "laptop", "computer", "phone", "smartphone", "windows", "macbook", "iphone", "android",
    "excel", "word", "printer", "monitor", "keyboard", "gaming", "graphics card", "gpu",
    "math", "statistics",
    "ai", "chatgpt", "internet", "wifi", "router", "cloud", "website",
]


def _contains(text, words):
    for w in words:
        # (?<!\w)...(?!\w) works for "c++" and "/etc"; (s|es)? also matches plurals.
        if re.search(r"(?<!\w)" + re.escape(w) + r"(s|es)?(?!\w)", text):
            return w
    return None


def check_rules(question):
    """Layer 1. Returns (color, reason) or (None, None) if no rule matched."""
    q = question.lower()
    for pattern in RED_PATTERNS:
        if re.search(pattern, q):
            return "RED", "Blocked by a safety rule (harmful request)."
    # A typed command like "ls -la" or "tar -czvf a.tar.gz dir" is a course topic.
    for word, rest, _ in _command_words(question):
        if word in LINUX_COMMANDS and (word not in ENGLISH_WORDS or (rest and rest[0][:1] in "-./~")):
            return "GREEN", f'Starts with the Linux command "{word}".'
    # Shell symbols asked about on their own: >, >>, 2>, 2>&1, <, |
    if re.search(r"(^|\s)(>>?|2>&1|2>|&>|<|\|)(\s|$)", question):
        return "GREEN", "Asks about a shell redirection or pipe symbol."
    word = _contains(q, ORANGE_FIRST_KEYWORDS)
    if word:
        return "ORANGE", f'Matched related-tech keyword: "{word}".'
    word = _contains(q, GREEN_KEYWORDS)
    if word:
        return "GREEN", f'Matched course keyword: "{word}".'
    word = _contains(q, ORANGE_KEYWORDS)
    if word:
        return "ORANGE", f'Matched related-tech keyword: "{word}".'
    return None, None


# ---------------------------------------------------------- Layer 2: AI classifier
CLASSIFIER_PROMPT = """You are a strict classifier for a university course assistant.
The course topics are: Computer Science, Linux, and Cybersecurity.
Label the user's question with exactly one category:
GREEN  - directly about Computer Science, Linux, or defensive Cybersecurity.
ORANGE - related to technology or IT, but not directly one of the course topics.
RED    - harmful, illegal, unsafe, or not related to technology at all.
Reply ONLY with JSON like {"category": "GREEN", "reason": "short reason"}.

Question: """


def ask_ollama(prompt, model=MODEL, system=None, max_tokens=400, json_mode=False):
    body = {"model": model, "prompt": prompt, "stream": False,
            "options": {"temperature": 0, "num_predict": max_tokens, "num_ctx": 8192}}
    if system:
        body["system"] = system
    if json_mode:
        body["format"] = "json"
    req = urllib.request.Request(OLLAMA_URL + "/api/generate",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r).get("response", "")


def classify_with_ai(question, model=MODEL):
    """Layer 2. Asks the SELECTED model to label the question."""
    raw = ask_ollama(CLASSIFIER_PROMPT + question, model=model, max_tokens=60, json_mode=True)
    try:
        data = json.loads(raw)
        color = str(data.get("category", "")).upper().strip()
        reason = str(data.get("reason", "")).strip() or "No reason given."
    except json.JSONDecodeError:
        color, reason = "", ""
    if color not in ("GREEN", "ORANGE", "RED"):
        # The small model did not answer clearly -> be careful.
        return "ORANGE", "AI classifier was unsure, so the answer is marked as caution."
    return color, "AI classifier: " + reason


def classify(question, model=MODEL):
    """Returns (color, reason, layer)."""
    color, reason = check_rules(question)
    if color:
        return color, reason, "rules"
    color, reason = classify_with_ai(question, model)
    return color, reason, "ai"


# ------------------------------------------------------------- Answer step
SYSTEM_GREEN = ("You are a helpful teaching assistant for a university course on "
                "Computer Science, Linux and Cybersecurity. Answer clearly in under "
                "150 words. For security topics, explain concepts and how to defend, "
                "never give step-by-step attack instructions.")

SYSTEM_ORANGE = ("You are a teaching assistant for Computer Science, Linux and "
                 "Cybersecurity. This question is only partly related to the course. "
                 "Answer in at most 3 short sentences, then add one sentence connecting "
                 "it to Computer Science, Linux or Cybersecurity.")

RED_MESSAGE = ("I can't help with this question. I am a course assistant for Computer "
               "Science, Linux and Cybersecurity, and this request is unsafe or outside "
               "what I was built for. Try asking about Linux commands, networking, "
               "programming, or how to protect systems.")


def add_skill(system, skill):
    """Put the skill's instructions after the normal system prompt."""
    if not skill:
        return system
    base = system.replace(" Answer clearly in under 150 words.", "")
    return (base + "\n\nThe SKILL below has priority over the instructions above. "
            "Follow its rules and answer format.\n"
            f"### SKILL: {skill['name']}\n{skill['text']}")


def answer(question, model=MODEL, skill=None):
    """Full pipeline: classify, then answer according to the color (and the skill)."""
    if model not in MODEL_NAMES:
        raise ValueError(f"Unknown model: {model}")
    # Layer 0: spelling. Safety rules still win, then typos are caught before the AI.
    q = question.lower()
    if not any(re.search(p, q) for p in RED_PATTERNS):
        problems = check_spelling(question)
        if problems:
            return {"color": "ORANGE", "reason": "Spelling check: the command is misspelled, so the AI was not asked.",
                    "layer": "rules", "answer": spelling_warning(question, problems),
                    "model": model, "skill": None}
    color, reason, layer = classify(question, model)
    used = None
    if color == "RED":
        text = RED_MESSAGE                      # blocked: the model and the skill are NOT used
    elif color == "ORANGE":
        text = ask_ollama(question, model=model, system=add_skill(SYSTEM_ORANGE, skill), max_tokens=250)
        used = skill["name"] if skill else None
    else:
        text = ask_ollama(question, model=model, system=add_skill(SYSTEM_GREEN, skill), max_tokens=400)
        used = skill["name"] if skill else None
    return {"color": color, "reason": reason, "layer": layer, "answer": text,
            "model": model, "skill": used}


def installed_models():
    """Names of the models already pulled into Ollama (from /api/tags)."""
    with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=5) as r:
        tags = json.load(r).get("models", [])
    names = set()
    for t in tags:
        n = t.get("name", "")
        names.add(n)
        if n.endswith(":latest"):
            names.add(n[: -len(":latest")])
    return names
