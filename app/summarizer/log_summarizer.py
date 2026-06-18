import requests, re, json as _json
class config:
    def __init__(self, mode="normal", ollama_url="http://localhost:11434/api/generate", model="gemma:2b", keep_alive=None):
        self.mode = mode
        self.url = ollama_url
        self.model = model
        self.keep_alive = keep_alive  # passed to Ollama keep_alive field when set
        self.CUTOFFS = ["**Additional", "**Note", "**Recommend", "**Suggest", "**Solution", "**Troubleshoot", "**Key", "**Summary", "\n\n\n"]
        self.model_options = {"num_predict":150,"temperature":0.1,"top_p":0.9,"top_k":40,"repeat_penalty":1.2,"num_ctx":2048}
        self.prompt_template = """These are log lines from a system. Summarize the problems in 2-3 sentences.
State what failed, what the error is, and how many times it occurred if repeated.
Use only information from the log. Do not add solutions or recommendations.

Log lines:
{clean}

Problems summary:"""

class LogSummarizer(config):
    def __init__(self, mode="normal", ollama_url="http://localhost:11434/api/generate", model="gemma:2b", keep_alive=None):
        super().__init__(mode, ollama_url, model, keep_alive)

    def _llm_summary(self, clean):
        prompt = self.prompt_template.format(clean=clean)
        try:
            body: dict = {
                "model": self.model, "prompt": prompt, "stream": False,
                "options": self.model_options,
            }
            if self.keep_alive is not None:
                body["keep_alive"] = self.keep_alive
            r = requests.post(self.url, json=body, timeout=60)
            r.raise_for_status()
            raw = r.json().get("response","").strip()
            # Strip leading markdown headings the model sometimes prepends
            raw = re.sub(r'^#+\s*.*?\n', '', raw).strip()
            # Trim at common hallucinated continuation markers
            for c in self.CUTOFFS:
                i = raw.find(c)
                if i > 0: raw = raw[:i].strip()
            return raw
        except Exception as e:
            return f"LLM error: {e}"

    _PLAIN_ERROR_RE = re.compile(
        r'\b(error|fail(ed|ure)?|denied|not writable|cannot|can\'t|exception|crash|abort|panic|killed|oom|segfault)\b',
        re.IGNORECASE,
    )
    _PLAIN_WARN_RE = re.compile(
        r'\b(warn(ing)?|deprecated|skipping|skip(ped)?|missing|timeout)\b',
        re.IGNORECASE,
    )

    def _normalize_line(self, line: str) -> str:
        """Normalize a single log line to '[LEVEL] message' format for the LLM."""
        stripped = line.strip()
        # JSON log line
        if stripped.startswith("{"):
            try:
                obj = _json.loads(stripped)
                level = str(obj.get("level", "")).upper()
                msg = obj.get("message") or obj.get("msg") or obj.get("error", "")
                ts = obj.get("timestamp") or obj.get("time", "")
                ts_str = f"{ts} " if ts else ""
                return f"{ts_str}[{level}] {msg}" if level else f"{ts_str}{msg}"
            except Exception:
                pass
        # Plain text — tag obvious error/warn patterns so LLM can prioritize them
        if self._PLAIN_ERROR_RE.search(stripped):
            return f"[ERROR] {stripped}"
        if self._PLAIN_WARN_RE.search(stripped):
            return f"[WARN] {stripped}"
        return line

    def _normalize(self, text: str) -> str:
        return "\n".join(self._normalize_line(l) for l in text.splitlines())

    _PROBLEM_RE = re.compile(
        r'\[?(ERROR|WARN(ING)?|CRITICAL|FATAL)\]?|'
        r'\b(fail(ed|ure)?|denied|not writable|cannot|can\'t|exception|crash|oom|panic|killed|segfault)\b',
        re.IGNORECASE,
    )

    def _extract_problems(self, compressed: str) -> str:
        """Return only error/warn lines from compressed output for LLM input."""
        lines = [l for l in compressed.splitlines() if self._PROBLEM_RE.search(l)]
        return "\n".join(lines)

    def _fingerprint(self, line: str) -> str:
        """Message skeleton: strip timestamp prefix and long numeric IDs (PIDs, ports)."""
        s = re.sub(
            r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[\d.+:Z-]*\s*',
            '', line
        )
        s = re.sub(r'\b\d{5,}\b', 'N', s)
        return s.strip()

    def _compress(self, text: str) -> str:
        """
        Deduplicate and compress repeating log lines.

        Pass 1 — consecutive run collapse:
          3+ consecutive lines with the same fingerprint → keep first,
          append  [Nx tekrar]  suffix.

        Pass 2 — global non-consecutive dedup:
          Lines seen again later → skip; first occurrence gets  [+N tekrar]  annotation.
        """
        raw = [l.rstrip() for l in text.split("\n") if l.strip()]

        # --- Pass 1: consecutive runs ---
        after_p1: list[str] = []
        i = 0
        while i < len(raw):
            line = raw[i]
            fp = self._fingerprint(line)
            j = i + 1
            while j < len(raw) and self._fingerprint(raw[j]) == fp:
                j += 1
            count = j - i
            if count >= 3:
                after_p1.append(f"{line}  [{count}x repeated]")
            else:
                after_p1.extend(raw[i:j])
            i = j

        # --- Pass 2: global dedup (non-consecutive) ---
        seen: dict[str, int] = {}   # fingerprint → index in final list
        extra: dict[str, int] = {}  # fingerprint → extra-occurrence count
        final: list[str] = []

        for line in after_p1:
            fp = self._fingerprint(line)
            if fp in seen:
                extra[fp] = extra.get(fp, 0) + 1
            else:
                seen[fp] = len(final)
                final.append(line)

        for fp, cnt in extra.items():
            idx = seen[fp]
            final[idx] = final[idx] + f"  [+{cnt} more]"

        return "\n".join(final)

    def summarize(self, log_text: str) -> str:
        normalized = self._normalize(log_text)
        compressed = self._compress(normalized)
        if not compressed.strip():
            return "No output."
        if self.mode == "llm":
            # Give LLM only the problem lines — small models get confused by full logs
            problems = self._extract_problems(compressed)
            llm_input = problems if problems.strip() else compressed
            analysis = self._llm_summary(llm_input)
            return f"**Status Analysis**\n{analysis}"
        return compressed
