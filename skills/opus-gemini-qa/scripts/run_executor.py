#!/usr/bin/env python3
"""
Opus 5.5 (Orquestrador & QA) + Gemini 4 Hydrogen (Executor) Runner.

Multiplataforma (Windows/macOS/Linux), somente stdlib (Python 3.9+).
Gerencia Git worktrees isolados, executa o CLI `gemini` ou `agy`, coleta
diffs/logs por rodada de QA e aplica alteracoes aprovadas no repo principal.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_CLI = os.environ.get("OPUS_GEMINI_CLI", "auto").strip().lower()
DEFAULT_MODEL = os.environ.get("OPUS_GEMINI_MODEL", "gemini-4-hydrogen").strip()
DEFAULT_APPROVAL_MODE = os.environ.get("OPUS_GEMINI_APPROVAL_MODE", "auto_edit").strip()
DEFAULT_MAX_ROUNDS = int(os.environ.get("OPUS_GEMINI_MAX_ROUNDS", "3"))

RUNS_ROOT = Path(
    os.environ.get(
        "OPUS_GEMINI_RUNS_DIR",
        str(Path(tempfile.gettempdir()) / "opus-gemini-qa-runs"),
    )
)

EXECUTOR_FOOTER = """
---
[REGRAS OBRIGATORIAS DO EXECUTOR]
- Trabalhe apenas dentro do diretorio atual (worktree isolado).
- NAO execute `git commit`, `git push`, `git tag`, `git checkout` ou `gh pr create`.
- NAO desabilite testes nem regras de lint para mascarar falhas.
- Ao concluir, encerre sua resposta exatamente com estas 3 linhas:
STATUS: DONE | DONE_WITH_CONCERNS | BLOCKED
FILES_CHANGED: <caminhos relativos separados por virgula ou NONE>
SUMMARY: <resumo objetivo em ate 5 linhas>
"""


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-")
    return (cleaned or "task")[:36]


def run_cmd(
    cmd: List[str],
    cwd: Optional[Path] = None,
    input_text: Optional[str] = None,
    timeout: Optional[int] = None,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )


def resolve_executable(name: str) -> Optional[List[str]]:
    """
    Resolve CLI executable. On Windows, unpacks npm .cmd shims to `node <script>`
    when possible to avoid cmd.exe argument/newline truncation issues.
    """
    found = shutil.which(name)
    if not found:
        return None
    found_path = Path(found)
    if os.name == "nt" and found_path.suffix.lower() == ".cmd":
        try:
            content = found_path.read_text(encoding="utf-8", errors="ignore")
            # Typical npm shim: "%_prog%"  "%dp0%\node_modules\...\index.js" %*
            match = re.search(r'"%dp0%\\([^"]+\.(?:js|mjs|cjs))"', content, re.IGNORECASE)
            if match:
                script_path = found_path.parent / match.group(1)
                node_exe = shutil.which("node")
                if script_path.exists() and node_exe:
                    return [node_exe, str(script_path)]
            exe_match = re.search(r'"%dp0%\\([^"]+\.exe)"', content, re.IGNORECASE)
            if exe_match:
                exe_path = found_path.parent / exe_match.group(1)
                if exe_path.exists():
                    return [str(exe_path)]
        except OSError:
            pass
    return [str(found_path)]


def detect_git_root(start_dir: Path) -> Optional[Path]:
    try:
        res = run_cmd(["git", "rev-parse", "--show-toplevel"], cwd=start_dir, timeout=10)
        if res.returncode == 0 and res.stdout.strip():
            return Path(res.stdout.strip())
    except Exception:
        pass
    return None


def list_gemini_models(gemini_cmd: List[str]) -> Tuple[List[str], Optional[str]]:
    try:
        res = run_cmd(gemini_cmd + ["--list-models"], timeout=20)
        combined = (res.stdout or "") + "\n" + (res.stderr or "")
        if res.returncode != 0:
            return [], combined.strip()
        models: List[str] = []
        for line in combined.splitlines():
            m = re.match(r"^\s*([a-zA-Z0-9._-]+)\s+\(([^)]+)\)\s*$", line)
            if m:
                models.append(m.group(1))
        return models, None
    except Exception as exc:
        return [], str(exc)


def choose_cli(requested: str) -> Tuple[Optional[str], Optional[List[str]]]:
    req = (requested or "auto").lower()
    if req in ("agy", "auto"):
        cmd = resolve_executable("agy")
        if cmd:
            return "agy", cmd
        if req == "agy":
            return None, None
    if req in ("gemini", "auto"):
        cmd = resolve_executable("gemini")
        if cmd:
            return "gemini", cmd
    return None, None


def load_meta(run_id: str) -> Tuple[Path, Dict[str, Any]]:
    run_dir = RUNS_ROOT / run_id
    meta_path = run_dir / "meta.json"
    if not meta_path.exists():
        raise SystemExit(f"Erro: runId '{run_id}' nao encontrado em {RUNS_ROOT}")
    return run_dir, json.loads(meta_path.read_text(encoding="utf-8"))


def save_meta(run_dir: Path, meta: Dict[str, Any]) -> None:
    (run_dir / "meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def get_untracked_files(worktree: Path) -> List[str]:
    res = run_cmd(
        ["git", "ls-files", "--others", "--exclude-standard"], cwd=worktree, timeout=15
    )
    if res.returncode != 0:
        return []
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def parse_executor_contract(text: str) -> Dict[str, Any]:
    status = "UNKNOWN"
    files_changed: List[str] = []
    summary_lines: List[str] = []

    status_matches = re.findall(
        r"^STATUS:\s*(DONE_WITH_CONCERNS|DONE|BLOCKED|NEEDS_CONTEXT)\b",
        text,
        re.MULTILINE,
    )
    if status_matches:
        status = status_matches[-1]

    files_matches = re.findall(r"^FILES_CHANGED:\s*(.+)$", text, re.MULTILINE)
    if files_matches:
        raw = files_matches[-1].strip()
        if raw.upper() != "NONE":
            files_changed = [f.strip() for f in raw.split(",") if f.strip()]

    summary_match = re.search(r"^SUMMARY:\s*(.+)$", text, re.MULTILINE)
    if summary_match:
        summary_lines.append(summary_match.group(1).strip())

    return {
        "reportedStatus": status,
        "reportedFiles": files_changed,
        "reportedSummary": " ".join(summary_lines),
    }


def cmd_doctor(args: argparse.Namespace) -> int:
    cwd = Path(args.repo).resolve() if args.repo else Path.cwd().resolve()
    git_root = detect_git_root(cwd)
    gemini_cmd = resolve_executable("gemini")
    agy_cmd = resolve_executable("agy")
    claude_cmd = resolve_executable("claude")

    gemini_version = None
    gemini_models: List[str] = []
    gemini_error = None
    if gemini_cmd:
        v = run_cmd(gemini_cmd + ["--version"], timeout=15)
        gemini_version = (v.stdout or v.stderr).strip()
        gemini_models, gemini_error = list_gemini_models(gemini_cmd)

    agy_version = None
    if agy_cmd:
        v = run_cmd(agy_cmd + ["--version"], timeout=15)
        agy_version = (v.stdout or v.stderr).strip()

    claude_version = None
    if claude_cmd:
        v = run_cmd(claude_cmd + ["--version"], timeout=15)
        claude_version = (v.stdout or v.stderr).strip()

    model = args.model or DEFAULT_MODEL
    hints: List[str] = []
    if not git_root:
        hints.append("Diretorio atual nao e um repositorio Git; worktree isolado exigira um repo Git (ou --no-worktree).")
    if not gemini_cmd and not agy_cmd:
        hints.append("Nenhum executor encontrado (gemini ou agy). Instale @google/gemini-cli ou Antigravity CLI.")
    if gemini_cmd and gemini_models and model not in gemini_models:
        hints.append(
            f"Modelo '{model}' nao apareceu em `gemini --list-models` ({', '.join(gemini_models)}). "
            "Habilite preview features no Gemini CLI, use `agy`, ou passe --model <modelo-disponivel>."
        )
    if gemini_error:
        hints.append(f"Aviso ao listar modelos do gemini: {gemini_error}")

    report = {
        "ok": bool(gemini_cmd or agy_cmd),
        "python": sys.version.split()[0],
        "cwd": str(cwd),
        "gitRoot": str(git_root) if git_root else None,
        "runsRoot": str(RUNS_ROOT),
        "defaults": {
            "cli": DEFAULT_CLI,
            "model": model,
            "approvalMode": DEFAULT_APPROVAL_MODE,
            "maxRounds": DEFAULT_MAX_ROUNDS,
        },
        "executables": {
            "claude": {"installed": bool(claude_cmd), "launch": claude_cmd, "version": claude_version},
            "gemini": {
                "installed": bool(gemini_cmd),
                "launch": gemini_cmd,
                "version": gemini_version,
                "models": gemini_models,
            },
            "agy": {"installed": bool(agy_cmd), "launch": agy_cmd, "version": agy_version},
        },
        "hints": hints,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


def cmd_init(args: argparse.Namespace) -> int:
    cwd = Path(args.repo).resolve() if args.repo else Path.cwd().resolve()
    git_root = detect_git_root(cwd)
    use_worktree = not args.no_worktree

    if use_worktree and not git_root:
        print(
            json.dumps(
                {
                    "error": "Repositorio Git nao encontrado. Use um repositorio Git ou passe --no-worktree.",
                    "cwd": str(cwd),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 1

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_id = f"{stamp}-{slugify(args.task)}"
    run_dir = RUNS_ROOT / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    if use_worktree and git_root:
        worktree_path = run_dir / "worktree"
        res = run_cmd(
            ["git", "worktree", "add", "--detach", str(worktree_path), "HEAD"],
            cwd=git_root,
            timeout=60,
        )
        if res.returncode != 0:
            print(
                json.dumps(
                    {
                        "error": "Falha ao criar git worktree.",
                        "stderr": res.stderr.strip(),
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return 1
    else:
        worktree_path = git_root or cwd

    meta = {
        "runId": run_id,
        "task": args.task,
        "createdAt": now_iso(),
        "repoRoot": str(git_root or cwd),
        "worktreePath": str(worktree_path),
        "isolatedWorktree": use_worktree,
        "maxRounds": args.max_rounds or DEFAULT_MAX_ROUNDS,
        "rounds": [],
    }
    save_meta(run_dir, meta)
    print(json.dumps({"runId": run_id, "runDir": str(run_dir), **meta}, indent=2, ensure_ascii=False))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    run_dir, meta = load_meta(args.run_id)
    worktree = Path(meta["worktreePath"])
    brief_path = Path(args.brief).resolve()
    if not brief_path.exists():
        raise SystemExit(f"Erro: arquivo de brief nao encontrado: {brief_path}")

    cli_name, cli_cmd = choose_cli(args.cli or DEFAULT_CLI)
    if not cli_name or not cli_cmd:
        raise SystemExit(
            f"Erro: CLI executor '{args.cli or DEFAULT_CLI}' nao encontrado no PATH."
        )

    model = args.model or DEFAULT_MODEL
    approval_mode = args.approval_mode or DEFAULT_APPROVAL_MODE
    round_num = args.round
    brief_text = brief_path.read_text(encoding="utf-8")
    full_prompt = brief_text.rstrip() + "\n" + EXECUTOR_FOOTER

    # Keep a copy of the exact prompt sent for auditability
    (run_dir / f"round-{round_num}-prompt.md").write_text(full_prompt, encoding="utf-8")

    started = time.time()
    input_for_stdin: Optional[str] = None

    if cli_name == "gemini":
        exec_cmd = cli_cmd + [
            "-m",
            model,
            "--approval-mode",
            approval_mode,
            "--skip-trust",
            "-o",
            "text",
            "-p",
            "Siga rigorosamente as instrucoes fornecidas na entrada padrao (stdin).",
        ]
        input_for_stdin = full_prompt
    else:  # agy
        agy_mode = "plan" if approval_mode == "plan" else "accept-edits"
        exec_cmd = cli_cmd + [
            "--output-format",
            "json",
            "--mode",
            agy_mode,
            "--print-timeout",
            f"{args.timeout}s",
            "--add-dir",
            str(worktree),
            f"--print={full_prompt}",
        ]
        if model:
            exec_cmd = cli_cmd + ["--model", model] + exec_cmd[len(cli_cmd):]

    timed_out = False
    try:
        proc = run_cmd(
            exec_cmd,
            cwd=worktree,
            input_text=input_for_stdin,
            timeout=args.timeout,
        )
        exit_code = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = 124
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""

    elapsed = round(time.time() - started, 2)

    stdout_file = run_dir / f"round-{round_num}-stdout.log"
    stderr_file = run_dir / f"round-{round_num}-stderr.log"
    diff_file = run_dir / f"round-{round_num}-diff.patch"
    stdout_file.write_text(stdout, encoding="utf-8")
    stderr_file.write_text(stderr, encoding="utf-8")

    # Collect git status & diff
    git_status = ""
    diff_stat = ""
    untracked: List[str] = []
    if detect_git_root(worktree):
        st = run_cmd(["git", "status", "--short"], cwd=worktree, timeout=15)
        git_status = st.stdout.strip()
        ds = run_cmd(["git", "diff", "--stat"], cwd=worktree, timeout=15)
        diff_stat = ds.stdout.strip()
        df = run_cmd(["git", "diff", "--binary"], cwd=worktree, timeout=30)
        diff_file.write_text(df.stdout or "", encoding="utf-8")
        untracked = get_untracked_files(worktree)

    parsed = parse_executor_contract(stdout)
    stderr_preview = ""
    if exit_code != 0 and stderr.strip():
        stderr_preview = "\n".join(stderr.strip().splitlines()[-8:])
    round_result = {
        "round": round_num,
        "cli": cli_name,
        "model": model,
        "approvalMode": approval_mode,
        "exitCode": exit_code,
        "timedOut": timed_out,
        "elapsedSeconds": elapsed,
        "finishedAt": now_iso(),
        "stdoutLog": str(stdout_file),
        "stderrLog": str(stderr_file),
        "stderrPreview": stderr_preview,
        "diffPatch": str(diff_file),
        "gitStatus": git_status,
        "diffStat": diff_stat,
        "untrackedFiles": untracked,
        **parsed,
    }
    (run_dir / f"round-{round_num}-result.json").write_text(
        json.dumps(round_result, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    meta["rounds"] = [r for r in meta.get("rounds", []) if r.get("round") != round_num]
    meta["rounds"].append(round_result)
    save_meta(run_dir, meta)

    print(json.dumps(round_result, indent=2, ensure_ascii=False))
    return 0 if exit_code == 0 else exit_code


def cmd_diff(args: argparse.Namespace) -> int:
    _, meta = load_meta(args.run_id)
    worktree = Path(meta["worktreePath"])
    if not detect_git_root(worktree):
        print("Worktree nao e um repositorio Git.")
        return 1

    flag = ["--stat"] if args.stat else []
    res = run_cmd(["git", "diff"] + flag, cwd=worktree, timeout=30)
    if res.stdout:
        print(res.stdout)
    untracked = get_untracked_files(worktree)
    if untracked:
        print("=== Arquivos novos (untracked) ===")
        for rel in untracked:
            print(f"+ {rel}")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    _, meta = load_meta(args.run_id)
    if not meta.get("isolatedWorktree"):
        print(json.dumps({"applied": True, "note": "Execucao ja ocorreu no checkout principal."}, indent=2))
        return 0

    repo_root = Path(meta["repoRoot"])
    worktree = Path(meta["worktreePath"])

    diff_res = run_cmd(["git", "diff", "--binary"], cwd=worktree, timeout=30)
    patch = diff_res.stdout or ""
    untracked = get_untracked_files(worktree)

    applied_patch = False
    if patch.strip():
        check = run_cmd(["git", "apply", "--check", "-"], cwd=repo_root, input_text=patch, timeout=30)
        if check.returncode != 0:
            print(
                json.dumps(
                    {
                        "applied": False,
                        "error": "Conflito ao aplicar patch no checkout principal.",
                        "stderr": check.stderr.strip(),
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return 1
        apply_res = run_cmd(["git", "apply", "-"], cwd=repo_root, input_text=patch, timeout=30)
        if apply_res.returncode != 0:
            print(
                json.dumps(
                    {"applied": False, "error": apply_res.stderr.strip()},
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return 1
        applied_patch = True

    copied_files: List[str] = []
    for rel in untracked:
        src = worktree / rel
        dst = repo_root / rel
        if dst.exists() and not args.force:
            print(
                json.dumps(
                    {
                        "applied": False,
                        "error": f"Arquivo novo ja existe no repo principal: {rel}. Use --force para sobrescrever.",
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
            return 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied_files.append(rel)

    print(
        json.dumps(
            {
                "applied": True,
                "repoRoot": str(repo_root),
                "appliedPatch": applied_patch,
                "copiedUntrackedFiles": copied_files,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    run_dir, meta = load_meta(args.run_id)
    repo_root = Path(meta["repoRoot"])
    worktree = Path(meta["worktreePath"])

    removed_worktree = False
    if meta.get("isolatedWorktree") and worktree.exists():
        res = run_cmd(
            ["git", "worktree", "remove", "--force", str(worktree)],
            cwd=repo_root,
            timeout=30,
        )
        removed_worktree = res.returncode == 0
        if not removed_worktree and worktree.exists():
            shutil.rmtree(worktree, ignore_errors=True)
            run_cmd(["git", "worktree", "prune"], cwd=repo_root, timeout=15)
            removed_worktree = not worktree.exists()

    removed_dir = False
    if not args.keep_logs:
        shutil.rmtree(run_dir, ignore_errors=True)
        removed_dir = not run_dir.exists()

    print(
        json.dumps(
            {
                "runId": args.run_id,
                "removedWorktree": removed_worktree,
                "removedRunDir": removed_dir,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    if args.run_id:
        _, meta = load_meta(args.run_id)
        print(json.dumps(meta, indent=2, ensure_ascii=False))
        return 0

    if not RUNS_ROOT.exists():
        print(json.dumps({"runs": []}, indent=2))
        return 0

    runs = []
    for p in sorted(RUNS_ROOT.iterdir(), reverse=True):
        mp = p / "meta.json"
        if mp.exists():
            try:
                m = json.loads(mp.read_text(encoding="utf-8"))
                runs.append(
                    {
                        "runId": m.get("runId"),
                        "task": m.get("task"),
                        "createdAt": m.get("createdAt"),
                        "rounds": len(m.get("rounds", [])),
                        "worktreeExists": Path(m.get("worktreePath", "")).exists(),
                    }
                )
            except Exception:
                pass
    print(json.dumps({"runsRoot": str(RUNS_ROOT), "runs": runs}, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_executor.py",
        description="Runner para Opus 5.5 (Orquestrador/QA) + Gemini 4 Hydrogen (Executor)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Verifica ambiente, CLIs e modelos disponiveis")
    p_doc.add_argument("--repo", help="Caminho do repositorio Git")
    p_doc.add_argument("--model", help="Modelo do executor para validar")
    p_doc.set_defaults(func=cmd_doctor)

    p_init = sub.add_parser("init", help="Cria worktree isolado e pasta da demanda")
    p_init.add_argument("--task", required=True, help="Nome curto da demanda")
    p_init.add_argument("--repo", help="Caminho do repositorio Git")
    p_init.add_argument("--no-worktree", action="store_true", help="Executa direto no repo atual")
    p_init.add_argument("--max-rounds", type=int, help="Limite maximo de rodadas de QA")
    p_init.set_defaults(func=cmd_init)

    p_run = sub.add_parser("run", help="Dispara uma rodada do executor no worktree")
    p_run.add_argument("--run-id", required=True)
    p_run.add_argument("--round", type=int, required=True)
    p_run.add_argument("--brief", required=True, help="Caminho para o arquivo Markdown do brief")
    p_run.add_argument("--cli", choices=["auto", "gemini", "agy"], default=DEFAULT_CLI)
    p_run.add_argument("--model", default=DEFAULT_MODEL)
    p_run.add_argument(
        "--approval-mode",
        choices=["auto_edit", "plan", "yolo"],
        default=DEFAULT_APPROVAL_MODE,
    )
    p_run.add_argument("--timeout", type=int, default=600)
    p_run.set_defaults(func=cmd_run)

    p_diff = sub.add_parser("diff", help="Mostra diff e arquivos novos do worktree para QA")
    p_diff.add_argument("--run-id", required=True)
    p_diff.add_argument("--stat", action="store_true")
    p_diff.set_defaults(func=cmd_diff)

    p_apply = sub.add_parser("apply", help="Aplica mudancas aprovadas no checkout principal")
    p_apply.add_argument("--run-id", required=True)
    p_apply.add_argument("--force", action="store_true")
    p_apply.set_defaults(func=cmd_apply)

    p_clean = sub.add_parser("cleanup", help="Remove worktree temporario")
    p_clean.add_argument("--run-id", required=True)
    p_clean.add_argument("--keep-logs", action="store_true")
    p_clean.set_defaults(func=cmd_cleanup)

    p_st = sub.add_parser("status", help="Lista execucoes ativas ou detalhes de um run-id")
    p_st.add_argument("--run-id")
    p_st.set_defaults(func=cmd_status)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
