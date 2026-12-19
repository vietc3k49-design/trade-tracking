#!/usr/bin/env python3
"""
Client goi Muse qua useapi.net (API ben thu ba, khong phai API chinh thuc Meta).

Chi dung khi ban chon che do API: ton 15 USD/thang cho useapi.net, phai them
tai khoan Muse (email/mat khau) vao useapi.net, va moi chat tieu han muc
tuan cua tai khoan Muse. Token doc tu bien moi truong USEAPI_TOKEN, khong
ghi token vao file/code.

API da kiem chung 19/12/2026:
  POST https://api.useapi.net/v1/muse/chats   {message: <=5000 ky tu}
  GET  https://api.useapi.net/v1/muse/chats/{chatId}   (poll ~10 giay)
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request

BASE_URL = "https://api.useapi.net/v1/muse"


class MuseApiError(RuntimeError):
    pass


def _request(method: str, path: str, token: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        BASE_URL + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "ignore")[:500]
        raise MuseApiError(f"HTTP {exc.code}: {body}") from exc


def ask_muse(message: str, token: str | None = None,
             poll_seconds: int = 10, timeout_seconds: int = 1800) -> str:
    """Gui mot yeu cau cho Muse, cho ket qua, tra ve text tra loi."""
    token = token or os.environ.get("USEAPI_TOKEN")
    if not token:
        raise MuseApiError("Chua dat bien moi truong USEAPI_TOKEN")
    if len(message) > 5000:
        raise MuseApiError(f"Message {len(message)} ky tu, vuot gioi han 5000")

    created = _request("POST", "/chats", token, {"message": message})
    chat_id = created.get("chatId") or created.get("id") or created.get("chat_id")
    if not chat_id:
        # Mot so phien ban tra ket qua ngay trong response tao chat
        text = extract_text(created)
        if text:
            return text
        raise MuseApiError(f"Khong thay chatId trong response: {str(created)[:300]}")

    # Uu tien doc SSE stream nhu vi du chinh thuc trong repo useapi/muse-api;
    # neu stream loi thi quay ve poll GET /chats/{chatId} moi ~10 giay.
    try:
        text = _read_stream(chat_id, token, timeout_seconds)
        if text.strip():
            return text
    except Exception:
        pass

    deadline = time.time() + timeout_seconds
    quoted = urllib.parse.quote(str(chat_id), safe="")
    while time.time() < deadline:
        time.sleep(poll_seconds)
        state = _request("GET", f"/chats/{quoted}", token)
        status = str(state.get("status", "")).lower()
        text = extract_text(state)
        if status in {"completed", "complete", "done", "finished"} and text:
            return text
        if status in {"failed", "error", "cancelled"}:
            raise MuseApiError(f"Chat {chat_id} trang thai {status}: {str(state)[:300]}")
        if text and status not in {"running", "pending", "processing", "queued"}:
            return text
    raise MuseApiError(f"Chat {chat_id} qua thoi gian cho {timeout_seconds}s")


def _read_stream(chat_id: str, token: str, timeout_seconds: int) -> str:
    quoted = urllib.parse.quote(str(chat_id), safe="")
    req = urllib.request.Request(
        f"{BASE_URL}/chats/{quoted}/stream",
        headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"},
    )
    pieces: list[str] = []
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data in {"[DONE]", ""}:
                break
            try:
                event = json.loads(data)
            except Exception:
                pieces.append(data)
                continue
            etype = str(event.get("type", "")).lower() if isinstance(event, dict) else ""
            text = extract_text(event)
            if text:
                pieces.append(text)
            if etype in {"turn.done", "done", "completed", "complete", "finished"}:
                break
    return "".join(pieces) if pieces and len(pieces[-1]) < 200 else "\n".join(pieces)


def extract_text(obj) -> str:
    """Lay text tra loi tu cac dang response khac nhau, phong thu."""
    if isinstance(obj, str):
        return obj
    if isinstance(obj, list):
        parts = [extract_text(x) for x in obj]
        return "\n".join(p for p in parts if p)
    if isinstance(obj, dict):
        for key in ("response", "result", "output", "text", "content", "message"):
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                return value
            if isinstance(value, (dict, list)):
                text = extract_text(value)
                if text:
                    return text
        for key in ("messages", "items", "data"):
            if key in obj:
                text = extract_text(obj[key])
                if text:
                    return text
    return ""


def extract_run_json(text: str) -> dict:
    """Tim object JSON chua khoa 'vessels' trong text tra loi cua Muse."""
    candidates = [text]
    candidates += re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    start = text.find("{")
    if start >= 0:
        candidates.append(text[start:])
    for cand in candidates:
        try:
            data = json.loads(cand)
        except Exception:
            continue
        if isinstance(data, dict) and isinstance(data.get("vessels"), list):
            return data
    raise MuseApiError("Khong tim thay JSON run (khoa 'vessels') trong tra loi Muse")
