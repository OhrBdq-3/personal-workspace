"""OpenAI-compatible chat client and local endpoint settings."""
import requests
import hashlib
import json
import threading
from urllib.parse import urlsplit


class ModelError(ValueError):
    pass


def endpoint(value):
    value = value.strip()
    url = urlsplit(value)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ModelError("Invalid API URL")
    return value


def parse_answer(text):
    if text.lstrip().startswith("{"):
        result = json.loads(text)
        if "error" in result:
            raise ValueError(str(result["error"])[:1024])
        answer = result["choices"][0]["message"]["content"]
    else:
        parts = []
        for line in text.splitlines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            if not data:
                continue
            event = json.loads(data)
            if "error" in event:
                raise ValueError(str(event["error"])[:1024])
            choices = event.get("choices")
            if choices:
                content = choices[0].get("delta", {}).get("content")
                if content:
                    parts.append(content)
        answer = "".join(parts)
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Model returned no answer text")
    return answer.strip()


def bearer_token(value):
    token = (value or "").strip()
    if not token:
        return ""
    parts = token.split(None, 1)
    if parts[0].lower() == "bearer":
        token = parts[1] if len(parts) == 2 else ""
    if not token or not token.isascii() or any(not 33 <= ord(ch) <= 126 for ch in token):
        raise ModelError("Invalid API Key: paste the Bearer token as a single line.")
    return token


def credential(url, secret=None):
    import ctypes as ct
    from ctypes import wintypes as wt

    class Credential(ct.Structure):
        _fields_ = [
            ("Flags", wt.DWORD), ("Type", wt.DWORD), ("TargetName", wt.LPWSTR),
            ("Comment", wt.LPWSTR), ("LastWritten", wt.FILETIME),
            ("CredentialBlobSize", wt.DWORD), ("CredentialBlob", ct.c_void_p),
            ("Persist", wt.DWORD), ("AttributeCount", wt.DWORD),
            ("Attributes", ct.c_void_p), ("TargetAlias", wt.LPWSTR),
            ("UserName", wt.LPWSTR),
        ]

    name = "PersonalWorkspace/" + hashlib.sha256(url.encode()).hexdigest()
    try:
        api = ct.WinDLL("Advapi32", use_last_error=True)
    except (AttributeError, OSError):
        raise ModelError("Windows Credential Manager unavailable. Use session-only mode.") from None
    pointer = ct.POINTER(Credential)
    api.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.POINTER(pointer)]
    api.CredWriteW.argtypes = [pointer, wt.DWORD]
    api.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
    api.CredFree.argtypes = [ct.c_void_p]
    api.CredFree.restype = None
    if secret is None:
        record = pointer()
        if api.CredReadW(name, 1, 0, ct.byref(record)):
            try:
                item = record.contents
                return ct.string_at(item.CredentialBlob, item.CredentialBlobSize).decode("utf-16-le")
            finally:
                api.CredFree(record)
    elif secret == "":
        if api.CredDeleteW(name, 1, 0):
            return
    else:
        raw = secret.encode("utf-16-le")
        blob = ct.create_string_buffer(raw)
        item = Credential(Type=1, TargetName=name, Persist=2, UserName="Workspace",
                          CredentialBlobSize=len(raw), CredentialBlob=ct.cast(blob, ct.c_void_p))
        if api.CredWriteW(ct.byref(item), 0):
            return
    code = ct.get_last_error()
    if code == 1168 and not secret:
        return ""
    raise ModelError(f"Windows Credential Manager ({code}). Use session-only mode.")


WEEK_FORMAT = {
    "zh": "一、本周完成工作\n二、正在推进事项\n三、下周工作计划\n\n按事项分点，每点一至两句。没有记录支持的栏目省略。",
    "en": "Completed this week\nWork in progress\nPlans for next week\n\nUse one or two sentences per item. Omit sections without supporting records."
}


class ModelClient:
    def __init__(self, store):
        self.store = store
        self.session_keys = {}
        self.lock = threading.RLock()
        with store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS model_config (id INTEGER PRIMARY KEY, url TEXT, model TEXT)")

            db.execute("CREATE TABLE IF NOT EXISTS weekly_template (id INTEGER PRIMARY KEY CHECK(id=1), content TEXT NOT NULL)")

    def template(self):
        with self.store.connect() as db:
            row = db.execute("SELECT content FROM weekly_template WHERE id=1").fetchone()
        return {"custom": row[0] if row else "", "defaults": WEEK_FORMAT}

    def save_template(self, data):
        value = data["custom"]
        if not isinstance(value, str) or len(value) > 8000:
            raise ModelError("Weekly template must be at most 8000 characters")
        with self.store.connect() as db:
            if value.strip():
                db.execute("INSERT OR REPLACE INTO weekly_template VALUES(1,?)", (value.strip(),))
            else:
                db.execute("DELETE FROM weekly_template WHERE id=1")
        return {"ok": True}

    def config(self):
        with self.store.connect() as db:
            row = db.execute("SELECT url, model FROM model_config WHERE id=1").fetchone()
        return dict(zip(("url", "model"), row or ("", "")))

    def save(self, data):
        url = endpoint(data["url"])
        model = data["model"].strip()
        if not model:
            raise ModelError("Enter a model ID")
        new_key = "" if data.get("removeKey") else bearer_token(data.get("key"))
        with self.lock, self.store.connect() as db:
            session_only = data.get("sessionOnly") is True
            if not session_only and (data.get("removeKey") or new_key):
                credential(url, new_key)
            db.execute("INSERT OR REPLACE INTO model_config VALUES(1,?,?)", (url, model))
            db.commit()
            if session_only:
                if data.get("removeKey"):
                    self.session_keys[url] = ""
                else:
                    self.session_keys[url] = new_key or self.session_keys.get(url, "")
            else:
                self.session_keys.pop(url, None)
        return {"ok": True}

    def chat(self, data):
        prompts = {
            "test": "Reply OK.",
            "week": "Write an editable weekly work summary from the supplied records only. Distinguish progress from completion. Cite the supplied [record numbers]. Do not invent facts.",
            "task": 'Return only JSON with string fields title and notes. Preserve requested dates and reminders in notes. Do not claim a reminder has been scheduled.'
        }
        prompt = prompts[data["mode"]]
        if data["mode"] == "week":
            template = self.template()
            layout = template["custom"] or template["defaults"]["en" if data.get("en") else "zh"]
            prompt += "\nUse the following report format and writing instructions:\n" + layout
        body = data.get("text", "")
        if len(body) > 60000:
            raise ModelError("Input exceeds 60000 characters")
        with self.lock:
            cfg = self.config()
            if not cfg["url"]:
                raise ModelError("Configure the model in Settings first")
            url = cfg["url"]
            key = self.session_keys[url] if url in self.session_keys else credential(url)
        key = bearer_token(key)
        payload = {"model": cfg["model"], "messages": [
            {"role": "system", "content": prompt + (" Answer in English." if data.get("en") else " Answer in Chinese.")},
            {"role": "user", "content": body or "OK"}], "stream": True,
                   "temperature": 0.7, "max_tokens": 100 if data["mode"] == "test" else 2048,
                   "chat_template_kwargs": {"enable_thinking": False}}
        if data["mode"] == "test":
            payload["messages"] = [{"role": "user", "content": "Reply OK."}]
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        def diagnostic(detail):
            text = f"POST {url}\n{detail}"
            if key:
                text = text.replace(key, "[redacted]")
            return ModelError(text)

        try:
            with requests.post(url, headers=headers, json=payload, stream=True,
                               timeout=(15, 120)) as response:
                if not response.ok:
                    detail = next(response.iter_content(4096), b"").decode("utf-8", "replace")
                    if response.status_code == 401:
                        auth = response.request.headers.get("Authorization", "")
                        if not auth:
                            hint = "No Authorization header on the final request."
                        elif key and auth == "Bearer " + key:
                            hint = "Bearer token sent; authentication rejected."
                        else:
                            hint = "Final Authorization differs from the configured Bearer token."
                        if response.history:
                            hint += " Request was redirected."
                        detail = hint + "\n" + detail
                    raise diagnostic(f"HTTP {response.status_code} {response.reason}\n{detail}")
                raw = bytearray()
                for chunk in response.iter_content(8192):
                    if len(raw) + len(chunk) > 2_000_000:
                        raise diagnostic("Response too large")
                    raw.extend(chunk)
                answer = parse_answer(raw.decode("utf-8-sig"))
        except requests.RequestException as exc:
            raise diagnostic(f"{type(exc).__name__}: {exc}") from None
        except ModelError:
            raise
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise diagnostic(f"Invalid model response: {exc}") from None
        return {"text": answer}
