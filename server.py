#!/usr/bin/env python3
"""
인스타 캐러셀 카드 자동 생성 도구 - 로컬 서버 (무료 버전)

Python 표준 라이브러리만 사용합니다 (추가 설치 불필요).
    python server.py
접속: http://localhost:8000

* 카드 배경은 브라우저에서 직접 그리는 디자인(그라디언트/패턴)이라 비용/키가 전혀 없습니다.
* 문구는 키 없이 로컬 템플릿으로 자동 생성됩니다.
  더 자연스러운 문구를 원할 때만 (선택) 무료 Gemini 키를 넣으면 AI 문구를 씁니다:
    1) https://aistudio.google.com/apikey 에서 무료 키 발급 (AI Studio 무료 등급)
    2) 환경변수:  (Windows)  set GEMINI_API_KEY=발급받은키
       또는 config.json 파일에  {"GEMINI_API_KEY": "발급받은키"}
"""

import json
import os
import sys
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------------------
# 설정
# ---------------------------------------------------------------------------
HOST = "127.0.0.1"
PORT = 8000

# 문구 생성용 텍스트 모델 (무료 등급으로 충분). 키가 없으면 클라이언트가 로컬 문구로 대체.
TEXT_MODEL = "gemini-2.5-flash"

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

ROOT = os.path.dirname(os.path.abspath(__file__))


def load_api_key():
    """환경변수 또는 config.json 에서 Gemini API 키를 읽는다."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    cfg_path = os.path.join(ROOT, "config.json")
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            return str(cfg.get("GEMINI_API_KEY", "")).strip()
        except (OSError, ValueError):
            return ""
    return ""


# ---------------------------------------------------------------------------
# Gemini 호출
# ---------------------------------------------------------------------------
def gemini_request(model, payload, api_key):
    """Gemini generateContent 를 호출하고 파싱된 dict 를 돌려준다."""
    url = "{base}/{model}:generateContent?key={key}".format(
        base=GEMINI_BASE, model=model, key=api_key
    )
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def generate_copy(brief, style, tone, count, api_key):
    """브리핑으로부터 카드 문구 구성을 생성한다."""
    count = max(5, min(10, int(count)))
    prompt = (
        "너는 감성적인 인스타그램 스토리텔러이자 카피라이터야.\n"
        "사용자의 요청(주제·의도·감정)을 그대로 살려서, 카드 {n}장으로 이어지는 "
        "'하나의 완결된 글'을 써줘. 각 카드는 이야기의 한 장면이고, 옆으로 넘길수록 "
        "이야기가 자연스럽게 이어져야 해.\n\n"
        "요청: {brief}\n"
        "스타일: {style}\n"
        "톤: {tone}\n\n"
        "작성 규칙:\n"
        "- 전체를 '기승전결' 흐름으로 구성해.\n"
        "  · 기(첫 1장): 장면을 열고 시선을 붙잡는 도입.\n"
        "  · 승(중간): 감정과 상황을 차곡차곡 쌓는 전개.\n"
        "  · 전(후반): 절정 또는 마음이 뒤집히는 전환.\n"
        "  · 결(마지막 1장): 여운이 남는 마무리(억지 광고 문구 금지).\n"
        "- 요청에 담긴 감정(예: 슬픔·그리움·따뜻함)을 문장의 톤으로 진하게 표현해. "
        "설명하지 말고 장면과 대사로 느끼게 해.\n"
        "- headline 은 그 카드에 '크게' 박힐 핵심 문장(1~2줄, 줄바꿈은 \\n). "
        "한 장에 한 호흡. 너무 길게 쓰지 마.\n"
        "- sub 는 headline 을 받쳐주는 짧은 한 줄(어울리지 않으면 빈 문자열 \"\").\n"
        "- 정보·리스트형 요청이면 기승전결 대신 자연스러운 흐름으로 써도 돼. "
        "요청의 성격에 맞춰 판단해.\n"
        "- 정확히 {n}장. 모든 문구는 한국어."
    ).format(n=count, brief=brief, style=style or "자유", tone=tone or "자유")

    schema = {
        "type": "object",
        "properties": {
            "cards": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "headline": {"type": "string"},
                        "sub": {"type": "string"},
                    },
                    "required": ["headline", "sub"],
                },
            }
        },
        "required": ["cards"],
    }

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": schema,
            "temperature": 0.9,
        },
    }
    result = gemini_request(TEXT_MODEL, payload, api_key)
    text = result["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(text)
    cards = parsed.get("cards", [])[:count]
    return {"topic": brief, "style": style, "cards": cards}


# ---------------------------------------------------------------------------
# HTTP 핸들러
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # 조용한 로그
        sys.stderr.write("  %s\n" % (fmt % args))

    # --- 유틸 ---
    def _send_json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self.send_error(404, "Not Found")
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        return json.loads(raw.decode("utf-8")) if raw else {}

    # --- 라우팅 ---
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/" or path == "/index.html":
            self._send_file(os.path.join(ROOT, "index.html"), "text/html; charset=utf-8")
            return
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            # 경로 탈출 방지
            safe = os.path.normpath(rel).replace("\\", "/")
            if safe.startswith("..") or safe.startswith("/"):
                self.send_error(403, "Forbidden")
                return
            full = os.path.join(ROOT, "static", *safe.split("/"))
            ctype = "text/plain"
            if full.endswith(".js"):
                ctype = "application/javascript; charset=utf-8"
            elif full.endswith(".css"):
                ctype = "text/css; charset=utf-8"
            self._send_file(full, ctype)
            return
        self.send_error(404, "Not Found")

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path != "/api/generate-copy":
            self.send_error(404, "Not Found")
            return

        api_key = load_api_key()
        if not api_key:
            # 키가 없어도 앱은 동작한다. 클라이언트가 로컬 문구로 대체하도록 신호만 보낸다.
            self._send_json({"error": "no_key", "code": "no_key"}, status=400)
            return

        try:
            data = self._read_body()
            out = generate_copy(
                data.get("brief", ""),
                data.get("style", ""),
                data.get("tone", ""),
                data.get("count", 6),
                api_key,
            )
            self._send_json(out)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            self._send_json(
                {"error": "Gemini API 오류 ({0}): {1}".format(e.code, detail)},
                status=502,
            )
        except Exception as e:  # noqa: BLE001
            self._send_json({"error": "서버 오류: {0}".format(e)}, status=500)


def main():
    key = load_api_key()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("=" * 62)
    print("  인스타 캐러셀 카드 생성 도구 (무료 버전)")
    print("  Serving on http://{0}:{1}".format(HOST, PORT))
    print("  배경/다운로드는 키 없이 무료로 동작합니다.")
    if key:
        print("  문구: AI 문구 사용 (GEMINI_API_KEY 감지됨 ...{0})".format(key[-4:]))
    else:
        print("  문구: 키 없이 로컬 자동 문구 사용 중")
        print("       (선택) 더 자연스러운 AI 문구를 원하면 무료 키 설정:")
        print("       set GEMINI_API_KEY=키  ·  https://aistudio.google.com/apikey")
    print("  종료: Ctrl+C")
    print("=" * 62)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n종료합니다.")
        server.shutdown()


if __name__ == "__main__":
    main()
