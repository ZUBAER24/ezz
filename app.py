# app.py — JXE-CRYPT decoder with smart filtering
#
# Filters out stdlib eval/exec noise (dataclasses, typing, etc.).
# Only captures REAL payload source (thousands of bytes, with actual code markers).

import sys
import os
import re
import traceback

XOR_KEY = 111
CAPTURE_FILE = "realdecode.py"
MIN_PAYLOAD_SIZE = 3000        # real br_engine payload is >10KB, stdlib fragments are <2KB
MIN_KEYWORD_HITS = 3           # real payload hits many of these

# Markers that confirm this is the br_engine payload, not stdlib
PAYLOAD_MARKERS = [
    "AccountGenerator", "account_loop_guest", "play_game", "run_account_worker",
    "JXE_create_team", "build_login_and_data_payloads", "br_engine",
    "aiohttp", "process_account_uid_pass", "get_payload",
    "MAJOR_LOGIN", "clientbp", "ppmainecoonghj",
    "def guest_register", "def refresh_account_profile",
    "asyncio.open_connection", "socket.socket",
]

# Stdlib filenames to ignore entirely
STDLIB_BLACKLIST = (
    "/dataclasses.py", "/typing.py", "/enum.py", "/abc.py",
    "/contextlib.py", "/functools.py", "/collections/",
    "/asyncio/", "/importlib/", "/inspect.py",
    "<frozen ", "<string>",
)

_captured = {"chunks": [], "done": False}


def _is_stdlib_caller(depth=2):
    """Check if eval/exec/compile was called from stdlib, not user payload."""
    try:
        frame = sys._getframe(depth)
        filename = frame.f_code.co_filename
        for bad in STDLIB_BLACKLIST:
            if bad in filename:
                return True
        return False
    except Exception:
        return False


def _looks_like_real_payload(text):
    """Confirm this is the actual decrypted source, not stdlib noise."""
    if not text or len(text) < MIN_PAYLOAD_SIZE:
        return False
    hits = sum(1 for m in PAYLOAD_MARKERS if m in text)
    return hits >= MIN_KEYWORD_HITS


def _install_hook():
    """Replace eval/exec/compile with smart-filtered hooks."""
    import builtins as _b
    real_eval = _b.eval
    real_exec = _b.exec
    real_compile = _b.compile

    def _try_capture(src, source_of_call):
        if not isinstance(src, (str, bytes)):
            return
        if _is_stdlib_caller(depth=3):
            return
        text = src if isinstance(src, str) else src.decode("utf-8", errors="ignore")
        if not _looks_like_real_payload(text):
            return
        if text in _captured["chunks"]:
            return
        _captured["chunks"].append(text)
        with open(CAPTURE_FILE, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"\n[✓] CAPTURED via {source_of_call}: {len(text)} bytes → {CAPTURE_FILE}")
        _captured["done"] = True

    def hooked_eval(src, *args, **kwargs):
        _try_capture(src, "eval")
        return real_eval(src, *args, **kwargs)

    def hooked_exec(src, *args, **kwargs):
        _try_capture(src, "exec")
        return real_exec(src, *args, **kwargs)

    def hooked_compile(src, filename, mode, *args, **kwargs):
        code = real_compile(src, filename, mode, *args, **kwargs)
        if mode == "exec":
            _try_capture(src, f"compile({filename})")
        return code

    _b.eval = hooked_eval
    _b.exec = hooked_exec
    _b.compile = hooked_compile
    return real_eval, real_exec, real_compile


def _restore_hook(saved):
    import builtins as _b
    real_eval, real_exec, real_compile = saved
    _b.eval = real_eval
    _b.exec = real_exec
    _b.compile = real_compile


def hook_run(target):
    print("=" * 70)
    print(f"  HOOK MODE — {target}")
    print("=" * 70)
    print(f"[*] Filtering out stdlib eval/exec noise (dataclasses, typing, etc.)")
    print(f"[*] Only capturing payload >= {MIN_PAYLOAD_SIZE} bytes with {MIN_KEYWORD_HITS}+ markers")
    print()

    if not os.path.exists(target):
        print(f"[!] File not found: {target}")
        return

    with open(target, "r", encoding="utf-8", errors="ignore") as f:
        src = f.read()

    try:
        compile(src, target, "exec")
    except SyntaxError as e:
        print(f"[✗] File is truncated — SyntaxError line {e.lineno}: {e.msg}")
        print(f"[!] Hook mode needs a COMPLETE file.")
        return

    saved = _install_hook()

    namespace = {
        "__name__": "__main__",
        "__file__": os.path.abspath(target),
        "__builtins__": __builtins__,
    }

    try:
        print(f"[*] Executing {len(src)} bytes with hook installed...\n")
        exec(compile(src, target, "exec"), namespace)
    except SystemExit:
        pass
    except Exception as e:
        print(f"\n[!] Runtime error: {type(e).__name__}: {e}")
        traceback.print_exc()
    finally:
        _restore_hook(saved)

    print()
    if _captured["done"]:
        print(f"[✓] SUCCESS — {len(_captured['chunks'])} payload(s) captured in {CAPTURE_FILE}")
        print(f"[✓] File size: {os.path.getsize(CAPTURE_FILE)} bytes")
        print()
        print(f"[*] Now run:  python {CAPTURE_FILE}  to verify it works")
    else:
        print(f"[!] No payload captured. Possible reasons:")
        print(f"    · File is truncated (missing final eval/exec)")
        print(f"    · Payload size < {MIN_PAYLOAD_SIZE} bytes")
        print(f"    · Fewer than {MIN_KEYWORD_HITS} markers found")
        print(f"    · The eval happened in a subprocess (not hooked)")


# ═══════════════════════════════════════════════════════════════════
#  Static fallback (kept from previous version)
# ═══════════════════════════════════════════════════════════════════
def xor_decode(nums):
    try:
        return ''.join(chr(x ^ XOR_KEY) for x in nums)
    except Exception:
        return None


def analyze(target):
    print("=" * 70)
    print(f"  STATIC ANALYSIS — {target}")
    print("=" * 70)
    if not os.path.exists(target):
        print(f"[!] Not found: {target}")
        return
    with open(target, "rb") as f:
        raw = f.read()
    try:
        src = raw.decode("utf-8")
    except UnicodeDecodeError:
        src = raw.decode("latin-1", errors="ignore")
    print(f"[*] {len(raw)} bytes, {len(src.splitlines())} lines\n")

    print("─" * 70)
    print("XOR-111 DECODED STRINGS")
    print("─" * 70)
    seen = set()
    for m in re.finditer(r'\b(\w+)\s*\(([\d,\s]+)\)', src):
        try:
            nums = [int(x.strip()) for x in m.group(2).split(',') if x.strip()]
            if not nums or len(nums) > 100:
                continue
            dec = xor_decode(nums)
            if dec and dec.isprintable() and dec not in seen:
                seen.add(dec)
                print(f"  {dec!r}")
        except (ValueError, TypeError):
            continue

    print()
    print("─" * 70)
    print("BYTE BLOB PAYLOADS")
    print("─" * 70)
    for m in re.finditer(r'^(\w+)\s*=\s*b[\'"]([^\'"]*)[\'"]', src, re.MULTILINE):
        print(f"  {m.group(1):34s}  {len(m.group(2)):>9} bytes")


def main():
    args = sys.argv[1:]
    mode = "auto"
    target = "br_engine.py"
    for a in args:
        if a == "--hook":
            mode = "hook"
        elif a == "--static":
            mode = "static"
        elif not a.startswith("--"):
            target = a

    print()
    print("╔" + "═" * 68 + "╗")
    print("║" + " " * 15 + "JXE-CRYPT v3.0 DECODER" + " " * 32 + "║")
    print("╚" + "═" * 68 + "╝")
    print()

    if not os.path.exists(target):
        print(f"[!] {target} not found. Save your obfuscated file there.")
        return

    if mode == "static":
        analyze(target)
        return
    if mode == "hook":
        hook_run(target)
        return

    with open(target, "rb") as f:
        raw = f.read()
    try:
        src = raw.decode("utf-8")
    except UnicodeDecodeError:
        src = raw.decode("latin-1", errors="ignore")

    try:
        compile(src, target, "exec")
        print(f"[auto] File compiles — running hook mode\n")
        hook_run(target)
    except SyntaxError as e:
        print(f"[auto] File is TRUNCATED (line {e.lineno}: {e.msg})")
        print(f"[auto] Running static analysis instead\n")
        analyze(target)
        print()
        print("─" * 70)
        print("  To capture the real payload, you need the COMPLETE file.")
        print("─" * 70)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\ninterrupted")