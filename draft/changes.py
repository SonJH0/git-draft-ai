"""Git 읽기와 전송 전 필터."""
import os
import re
import subprocess
from pathlib import Path


def git(*args):
    env = os.environ.copy()
    env.pop("OPENAI_API_KEY", None)
    env.pop("CODYSSEY_API_KEY", None)
    result = subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        env=env, capture_output=True, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise ValueError(f"git {args[0]} 실패. Git 저장소와 접근 권한을 확인하세요.")
    return result.stdout


def mask(text):
    text = re.sub(r"(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}|sk-[\w-]{8,}|gh[pousr]_[\w-]+|github_pat_\w+|01[016789][- ]?\d{3,4}[- ]?\d{4}", "[가림]", text)
    return re.sub(r"""(?im)(?:api[_-]?key|password|secret|token|authorization)["']?\s*[:=].*|bearer\s+\S+""", "[인증정보 가림]", text)


def collect(safe=True):
    if not Path(".git").exists():
        raise ValueError(".git이 있는 프로젝트 루트에서 실행하세요.")
    status = git("status", "--porcelain=v1", "--no-renames", "-z", "-uall")
    rows = [r for r in status.split("\0") if r]
    if not rows:
        return None
    files, labels = [], []
    for row in rows:
        name = row[3:]
        if re.search(r"(?i)(^|/)(\.env|credentials|id_rsa|secrets)|\.(key|pem|p12)$", name):
            continue
        if len(files) >= 10 and safe:
            break
        files.append(name)
        labels.append(row[:2] + " " + name)
    if not files:
        raise ValueError("전송 가능한 변경 파일이 없습니다. 민감 파일은 제외합니다.")
    paths = [":(literal)" + name for name in files]
    args = ["--no-ext-diff", "--no-textconv", "--no-color", "--no-renames"]
    staged = git("diff", "--cached", *args, "--", *paths)
    working = git("diff", *args, "--", *paths)
    raw = f"[스테이징]\n{staged}\n[작업 중]\n{working}"
    if "PRIVATE KEY-----" in raw:
        raise ValueError("개인 키가 감지되어 전송을 중단했습니다.")
    cleaned = mask(raw)
    limited = "\n".join(cleaned.splitlines()[:200])[:12000] if safe else cleaned
    notes = []
    if len(rows) > len(files) or limited != cleaned.rstrip("\n"):
        notes.append("일부 파일 또는 줄이 제외됐습니다.")
    if any(x.startswith("??") for x in labels):
        notes.append("?? 새 파일은 이름만 포함됩니다. 내용은 git add 후 확인하세요.")
    return {"status": mask("\n".join(labels)), "diff": limited, "notes": notes}
