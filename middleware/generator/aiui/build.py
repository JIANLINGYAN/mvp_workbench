"""Build the generated simulator/tests and read their measurements."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .errors import AIUIError, EnvironmentError
from .jsonio import write_json
from .paths import COMPONENT_ROOT, Project


def _candidate(env: str, component_rel: str, names: list[str]) -> str | None:
    explicit = os.environ.get(env)
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return str(path.resolve())
    component = COMPONENT_ROOT / component_rel
    if component.is_file() and os.access(component, os.X_OK):
        return str(component)
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def cmake() -> str:
    found = _candidate("AIUI_CMAKE", "tools/bin/cmake", ["cmake"])
    if not found:
        raise EnvironmentError(
            "ENV_BUILD",
            "cmake not found",
            "install CMake, or place a portable one at tools/bin/cmake "
            "(the component repo's middleware/tooling/scripts/bootstrap.sh does this)",
        )
    return found


def compiler() -> str:
    found = _candidate("AIUI_CC", "tools/bin/gcc", ["cc", "gcc", "clang"])
    if not found:
        raise EnvironmentError("ENV_BUILD", "C compiler not found", "install gcc/clang or set AIUI_CC")
    return found


def lvgl_dir(project: Project) -> Path:
    candidates = []
    if os.environ.get("AIUI_LVGL_DIR"):
        candidates.append(Path(os.environ["AIUI_LVGL_DIR"]))
    candidates += [
        project.root / ".aiui" / "vendor" / "lvgl" / "9.5.0",
        COMPONENT_ROOT / "tools" / "opt" / "lvgl-9.5.0",
        COMPONENT_ROOT / "middleware" / "tooling" / "engine" / "vendor" / "lvgl",
    ]
    for path in candidates:
        if (path / "lvgl.h").is_file():
            return path.resolve()
    raise EnvironmentError(
        "ENV_BUILD",
        "LVGL 9.5.0 source not found",
        "run `aiui fetch-lvgl --version 9.5.0` or set AIUI_LVGL_DIR",
    )


def sdl2_dir() -> Path | None:
    candidates = []
    if os.environ.get("AIUI_SDL2_DIR"):
        candidates.append(Path(os.environ["AIUI_SDL2_DIR"]))
    candidates += [COMPONENT_ROOT / "tools" / "sysroot", COMPONENT_ROOT / "tools" / "toolchain" / "sdl2"]
    for path in candidates:
        if (path / "usr" / "include" / "SDL2" / "SDL.h").is_file() or (path / "include" / "SDL2" / "SDL.h").is_file():
            return path.resolve()
    return None


def build(project: Project, *, clean: bool = False, jobs: int | None = None, sanitize: bool = False) -> dict[str, Any]:
    if not (project.root / "sim" / "CMakeLists.txt").is_file():
        raise AIUIError("E_NOT_GENERATED", "sim/CMakeLists.txt is missing", "run `aiui gen` first", exit_code=1)
    cm = cmake()
    cc = compiler()
    try:
        version_line = subprocess.run([cm, "--version"], capture_output=True, text=True, timeout=10).stdout.splitlines()[0]
        parts = [int(x) for x in version_line.split()[2].split(".")[:2]]
        fresh = tuple(parts) >= (3, 24)
    except Exception:  # noqa: BLE001
        fresh = False
    lvgl = lvgl_dir(project)
    sdl = sdl2_dir()
    build_dir = project.root / "build"
    if clean and build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    jobs = jobs or max(1, (os.cpu_count() or 4))
    if not fresh:
        cache = build_dir / "CMakeCache.txt"
        if cache.is_file():
            cache.unlink()
    args = [
        cm,
        *(["--fresh"] if fresh else []),
        "-S", str(project.root / "sim"),
        "-B", str(build_dir),
        "-DCMAKE_BUILD_TYPE=Debug",
        f"-DCMAKE_C_COMPILER={cc}",
        f"-DAIUI_ROOT={COMPONENT_ROOT}",
        f"-DAIUI_PROJECT={project.root}",
        f"-DAIUI_LVGL_DIR={lvgl}",
        f"-DAIUI_LVGL_CONF_DIR={COMPONENT_ROOT / 'middleware' / 'tooling' / 'engine'}",
    ]
    if sanitize:
        args.append("-DAIUI_SANITIZE=ON")
    if sdl:
        args.append(f"-DAIUI_SDL2_DIR={sdl}")
    start = time.time()
    cfg = subprocess.run(args, capture_output=True, text=True, timeout=180)
    (build_dir / "configure.log").write_text(cfg.stdout + cfg.stderr, encoding="utf-8")
    if cfg.returncode != 0:
        tail = (cfg.stderr or cfg.stdout).strip().splitlines()[-12:]
        raise AIUIError(
            "E_BUILD_CONFIGURE",
            "cmake configure failed",
            "\n".join(tail),
            exit_code=1,
            details={"log": str(build_dir / "configure.log")},
        )
    build_proc = subprocess.run(
        [cm, "--build", str(build_dir), "-j", str(jobs)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    (build_dir / "build.log").write_text(build_proc.stdout + build_proc.stderr, encoding="utf-8")
    if build_proc.returncode != 0:
        tail = (build_proc.stdout + build_proc.stderr).strip().splitlines()[-20:]
        raise AIUIError(
            "E_BUILD",
            "generated project failed to compile",
            "\n".join(tail),
            exit_code=1,
            details={"log": str(build_dir / "build.log")},
        )
    sim = build_dir / "sim_sdl"
    tests = sorted(build_dir.glob("test_*"))
    result = {
        "ok": True,
        "build_dir": str(build_dir),
        "sim": str(sim) if sim.is_file() else None,
        "tests": [str(p) for p in tests],
        "compiler": cc,
        "cmake": cm,
        "lvgl": str(lvgl),
        "sdl2": str(sdl) if sdl else "system",
        "seconds": round(time.time() - start, 2),
        "logs": {"configure": str(build_dir / "configure.log"), "build": str(build_dir / "build.log")},
    }
    write_json(build_dir / "build.json", result)
    return result


def size(project: Project) -> dict[str, Any]:
    import re

    sim = project.root / "build" / "sim_sdl"
    if not sim.is_file():
        raise AIUIError("E_NOT_BUILT", "simulator is missing", "run `aiui build`", exit_code=1)
    tool = COMPONENT_ROOT / "tools" / "sysroot" / "usr" / "bin" / "size"
    tool_path = str(tool) if tool.is_file() else shutil.which("size")
    if not tool_path:
        return {"ok": True, "tool": None, "bytes": sim.stat().st_size, "sections": {}}
    env = dict(os.environ)
    syslib = COMPONENT_ROOT / "tools" / "sysroot" / "usr" / "lib" / "x86_64-linux-gnu"
    if syslib.is_dir():
        env["LD_LIBRARY_PATH"] = str(syslib) + (os.pathsep + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    proc = subprocess.run([tool_path, "-A", str(sim)], capture_output=True, text=True, env=env)
    sections: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("."):
            try:
                sections[parts[0]] = int(parts[1])
            except ValueError:
                pass
    flash = sum(v for k, v in sections.items() if k in (".text", ".rodata", ".data"))
    ram = sum(v for k, v in sections.items() if k in (".data", ".bss"))
    return {
        "ok": proc.returncode == 0,
        "tool": tool_path,
        "bytes": sim.stat().st_size,
        "sections": sections,
        "flash_proxy": flash,
        "ram_static_proxy": ram,
        "note": "host ELF proxy; use a cross build for target estimates",
    }


def run_tests(project: Project) -> dict[str, Any]:
    build_dir = project.root / "build"
    if not build_dir.is_dir():
        raise AIUIError("E_NOT_BUILT", "build directory is missing", "run `aiui build`", exit_code=1)
    env = dict(os.environ)
    env.setdefault("SDL_VIDEODRIVER", "dummy")
    syslib = COMPONENT_ROOT / "tools" / "sysroot" / "usr" / "lib" / "x86_64-linux-gnu"
    if syslib.is_dir():
        env["LD_LIBRARY_PATH"] = str(syslib) + (os.pathsep + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    results = []
    for exe in sorted(build_dir.glob("test_*")):
        if not exe.is_file():
            continue
        proc = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120, cwd=str(project.root), env=env)
        results.append(
            {
                "name": exe.name,
                "ok": proc.returncode == 0,
                "exit": proc.returncode,
                "output": (proc.stdout + proc.stderr).strip()[-4000:],
            }
        )
    review = build_dir / "sim_review"
    if review.is_file():
        proc = subprocess.run([str(review), "--selftest"], capture_output=True, text=True, timeout=120,
                              cwd=str(project.root), env=env)
        results.append({"name": "sim_review", "ok": proc.returncode == 0, "exit": proc.returncode,
                        "output": (proc.stdout + proc.stderr).strip()[-2000:]})
    ok = bool(results) and all(r["ok"] for r in results)
    return {"ok": ok, "results": results}
