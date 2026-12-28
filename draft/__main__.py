import argparse
import os
import sys
import unicodedata

from .api import generate, payload
from .changes import collect, mask


def render(result, command):
    def line(field, limit=None):
        value = result.get(field) if isinstance(result, dict) else None
        if not isinstance(value, str):
            raise ValueError(f"응답 필드 오류 · {field}")
        value = "".join(c if not unicodedata.category(c).startswith("C") else " " for c in value)
        value = mask(" ".join(value.split()).lstrip("-*• "))
        if not value:
            raise ValueError(f"빈 응답 · {field}")
        if limit and len(value) > limit:
            return value[:limit-1].rstrip() + "…"
        return value

    lines = ["── 변경 요약 ──", line("summary")]
    if command != "pr":
        lines.extend(["── 커밋 메시지 ──", line("commit", 72)])
    if command != "commit":
        lines.extend(["── PR 제목 ──", line("pr", 80), "── PR 본문 ──"])
        for title, field in [("Why", "why"), ("What", "what"), ("How to Test", "test")]:
            lines.extend(["## " + title, "- " + line(field)])
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Git 변경을 읽고 한국어 초안을 출력합니다.")
    p.add_argument("command", choices=["all", "commit", "pr"], nargs="?", default="all")
    p.add_argument("--model", "-model", default="gpt-5.4-mini")
    p.add_argument("--temperature", "-temperature", type=float, help='생략하면 모델 기본값 사용')
    p.add_argument("--max-tokens", "-max-tokens", type=int, help='생략하면 서버 기본 한도 사용')
    p.add_argument("--why", default="확인 필요")
    p.add_argument("--requirements", default="")
    size = p.add_mutually_exclusive_group()
    size.add_argument("--safe-mode", "-safe-mode", action="store_true", default=True)
    size.add_argument("--full", action="store_true", help="파일·줄 제한 해제")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--preview", action="store_true", help="전송 자료만 확인")
    modes.add_argument("--demo", action="store_true", help="고정 예시로 출력 연습")
    opt = p.parse_args()
    if ((opt.temperature is not None and not 0 <= opt.temperature <= 2)
            or (opt.max_tokens is not None and opt.max_tokens < 1)):
        p.error("temperature는 0~2, max-tokens는 양수여야 합니다.")
    calls = 0
    try:
        data = collect(opt.safe_mode and not opt.full)
        if not data:
            print("변경 사항이 없습니다.")
            return 0
        data.update(reason=mask(opt.why), requirements=mask(opt.requirements))
        print("── 변경 파일 (전송 대상) ──\n" + data["status"])
        for note in data["notes"]:
            print("주의 ·", note)
        body = payload(opt, data)
        if opt.preview:
            print(data["diff"], data["reason"], data["requirements"], sep="\n")
            return 0
        if opt.demo:
            print("[모의 실행 · 실제 변경과 무관한 고정 예시]")
            result = dict(summary="주문 검색 조건에 주문 번호를 추가했습니다.",
                          commit="feat: 주문 번호로 주문 내역 검색 지원",
                          pr="주문 내역 검색에 주문 번호 조건 추가",
                          why="상품명이 같을 때 원하는 주문을 구분하기 위해서입니다.",
                          what="상품명과 주문 번호로 검색할 수 있습니다.",
                          test="같은 상품의 주문 두 건 중 한 주문 번호를 검색해 해당 건만 표시되는지 확인합니다.")
        else:
            key = os.getenv("CODYSSEY_API_KEY", "").strip()
            if not key:
                raise ValueError("코디세이 OpenAI 호환 키를 CODYSSEY_API_KEY 환경변수로 설정하세요.")
            print(f"코디세이 · {opt.model}")
            calls += 1
            result = generate(body, key)
        print(render(result, opt.command))
        print("── 적용 전 실제 변경 및 테스트 방법을 검토하세요. ──")
        return 0
    except FileNotFoundError:
        print("오류 · Git 설치와 PATH를 확인하세요.", file=sys.stderr)
    except (ValueError, RuntimeError, OSError) as exc:
        print("오류 ·", exc, file=sys.stderr)
    finally:
        print(f"API 호출 시도 {calls}회")
    return 1


if __name__ == "__main__":
    sys.exit(main())
