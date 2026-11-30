"""Test 5: weak cryptography.

MD5 or SHA-1 used for passwords, DES / 3DES / RC4 / Blowfish and ECB mode, non-cryptographic random
numbers used for tokens or passwords, and keys or IVs written into the code.

Python uses the AST. JavaScript / TypeScript and Java use tree-sitter calls.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from app.analyzer.security.base import (
    JS_LANGUAGES, SecurityProject, SourceFile, TestInfo, call_name, import_aliases, kwarg, make_finding, segment, span,
    ts_args, ts_calls, ts_function_of, ts_lines, ts_statement,
)

PASSWORD = re.compile(r"(?i)passw(or)?d|pwd|passphrase")
TOKENISH = re.compile(r"(?i)(token|passw(or)?d|pwd|secret|otp|nonce|salt|session_?id|api_?key|reset_?code|verification|csrf|invite_?code)")
WEAK_HASHES = {"hashlib.md5": "MD5", "hashlib.sha1": "SHA-1"}
RANDOM_CALLS = {"random.random", "random.randint", "random.choice", "random.choices", "random.getrandbits", "random.randrange",
                "random.sample", "random.uniform", "random.shuffle"}
WEAK_CIPHERS = {"Crypto.Cipher.DES.new": "DES", "Crypto.Cipher.DES3.new": "3DES", "Crypto.Cipher.ARC4.new": "RC4",
                "Crypto.Cipher.Blowfish.new": "Blowfish", "Cryptodome.Cipher.DES.new": "DES", "Cryptodome.Cipher.ARC4.new": "RC4"}

HASH_TEXT = dict(
    cwe="CWE-916", owasp="A02",
    why="MD5 and SHA-1 are fast, so a stolen password table can be cracked at billions of guesses per second, and they have no per-user salt.",
    fix="Hash passwords with a slow, salted algorithm made for passwords: bcrypt, argon2, or scrypt.",
    safe_example="from werkzeug.security import generate_password_hash, check_password_hash\nstored = generate_password_hash(password)",
)
CIPHER_TEXT = dict(
    cwe="CWE-327", owasp="A02",
    why="DES and RC4 can be broken with modest hardware, and ECB mode encrypts equal blocks to equal output, which leaks patterns in the data.",
    fix="Use AES in an authenticated mode such as GCM, or a high-level recipe like Fernet.",
    safe_example="from cryptography.fernet import Fernet\ntoken = Fernet(key).encrypt(data)  # key loaded from a secret store",
)
RANDOM_TEXT = dict(
    cwe="CWE-338", owasp="A02",
    why="The random module is predictable: after seeing a few outputs, an attacker can compute the next tokens or reset codes.",
    fix="Use the secrets module (or os.urandom) for anything that must be unguessable.",
    safe_example="import secrets\ntoken = secrets.token_urlsafe(32)",
)
KEY_TEXT = dict(
    cwe="CWE-321", owasp="A02",
    why="A key or IV written in the code is the same for every installation and is visible to anyone who reads the repository, so the encryption protects nothing.",
    fix="Load keys from a secret store or environment variable, and generate a fresh random IV or nonce for every message.",
    safe_example="key = base64.b64decode(os.environ['DATA_KEY'])\nnonce = os.urandom(12)",
)


def run(project: SecurityProject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in project.by_language("python"):
        out += _python(f)
    for f in project.by_language("javascript", "typescript", "java"):
        out += _tree_sitter(f)
    return out


def _context(f: SourceFile, tree: ast.Module, node: ast.AST) -> str:
    """The enclosing function's name and the statement's text: what the value is used for."""
    text = ""
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.lineno <= node.lineno <= (fn.end_lineno or fn.lineno):
            text = fn.name
    return text + " " + f.line(node.lineno)


def _python(f: SourceFile) -> list[dict[str, Any]]:
    tree = f.py()
    if tree is None:
        return []
    aliases = import_aliases(tree)
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = call_name(node, aliases)
        start, end = span(node)
        context = _context(f, tree, node)
        algo = WEAK_HASHES.get(name)
        if name == "hashlib.new" and node.args and isinstance(node.args[0], ast.Constant) and str(node.args[0].value).lower() in ("md5", "sha1"):
            algo = "MD5" if str(node.args[0].value).lower() == "md5" else "SHA-1"
        if algo and PASSWORD.search(context):
            out.append(make_finding(
                TEST, f, start, end, title=f"{algo} used for a password", severity="high", confidence="high",
                explanation=f"Line {start} hashes what looks like a password with {algo}.", **HASH_TEXT,
            ))
        elif name in WEAK_CIPHERS:
            out.append(make_finding(
                TEST, f, start, end, title=f"{WEAK_CIPHERS[name]} cipher", severity="high", confidence="high",
                explanation=f"Line {start} encrypts with {WEAK_CIPHERS[name]}, which is no longer considered secure.", **CIPHER_TEXT,
            ))
        elif name.endswith(("AES.new",)) and any("MODE_ECB" in segment(f, a) for a in node.args[1:2]):
            out.append(make_finding(
                TEST, f, start, end, title="AES in ECB mode", severity="high", confidence="high",
                explanation=f"Line {start} uses AES in ECB mode, which encrypts identical blocks identically.", **CIPHER_TEXT,
            ))
        elif name in ("cryptography.hazmat.primitives.ciphers.modes.ECB", "modes.ECB"):
            out.append(make_finding(
                TEST, f, start, end, title="ECB mode", severity="high", confidence="high",
                explanation=f"Line {start} selects ECB mode, which encrypts identical blocks identically.", **CIPHER_TEXT,
            ))
        elif name in RANDOM_CALLS and TOKENISH.search(context):
            out.append(make_finding(
                TEST, f, start, end, title="random used for a token", severity="high", confidence="medium",
                explanation=f"{name}() on line {start} produces a value that, from the surrounding names, is used as a token, password, or code.",
                **RANDOM_TEXT,
            ))
        if (name.endswith(".new") and ("Cipher" in name or "AES" in name)) or name.endswith(("Fernet", "AESGCM", "ChaCha20Poly1305")):
            key = node.args[0] if node.args else kwarg(node, "key")
            iv = kwarg(node, "iv") or kwarg(node, "nonce") or (node.args[2] if len(node.args) > 2 else None)
            for what, value in (("key", key), ("IV", iv)):
                if isinstance(value, ast.Constant) and isinstance(value.value, (str, bytes)) and len(value.value) >= 4:
                    raw = value.value.decode("latin-1") if isinstance(value.value, bytes) else value.value
                    out.append(make_finding(
                        TEST, f, start, end, title=f"Hardcoded {what}", severity="high", confidence="high",
                        explanation=f"The encryption {what} on line {start} is a literal in the code ({raw[:3]}...).",
                        secrets=[raw], **KEY_TEXT,
                    ))
    return out


def _tree_sitter(f: SourceFile) -> list[dict[str, Any]]:
    out = []
    for call, callee in ts_calls(f):
        args = ts_args(call)
        first = f.node_text(args[0]).strip("'\"`") if args else ""
        start, end = ts_lines(ts_statement(call))
        fn = ts_function_of(call)
        context = (f.node_text(fn)[:200] if fn is not None else "") + " " + f.line(start)
        last = callee.rsplit(".", 1)[-1]
        if f.language in JS_LANGUAGES:
            if last == "createHash" and first.lower() in ("md5", "sha1") and PASSWORD.search(context):
                out.append(make_finding(TEST, f, start, end, title=f"{first.upper()} used for a password", severity="high", confidence="high",
                                        explanation=f"Line {start} hashes what looks like a password with {first.upper()}.",
                                        **{**HASH_TEXT, "safe_example": "const hash = await bcrypt.hash(password, 12);"}))
            elif last in ("createCipheriv", "createCipher", "createDecipheriv") and re.search(r"(?i)des|rc4|ecb|blowfish", first):
                out.append(make_finding(TEST, f, start, end, title=f"Weak cipher {first}", severity="high", confidence="high",
                                        explanation=f"Line {start} uses the {first} cipher.",
                                        **{**CIPHER_TEXT, "safe_example": "crypto.createCipheriv('aes-256-gcm', key, crypto.randomBytes(12));"}))
            elif callee == "Math.random" and TOKENISH.search(context):
                out.append(make_finding(TEST, f, start, end, title="Math.random used for a token", severity="high", confidence="medium",
                                        explanation=f"Math.random() on line {start} produces a value that looks like it is used as a token or code.",
                                        **{**RANDOM_TEXT, "fix": "Use crypto.randomBytes or crypto.randomUUID.",
                                           "safe_example": "const token = crypto.randomBytes(32).toString('hex');"}))
            if last == "createCipheriv" and len(args) >= 3:
                for what, node in (("key", args[1]), ("IV", args[2])):
                    if node.type == "string":
                        raw = f.node_text(node).strip("'\"")
                        out.append(make_finding(TEST, f, start, end, title=f"Hardcoded {what}", severity="high", confidence="high",
                                                explanation=f"The encryption {what} on line {start} is a literal in the code.",
                                                secrets=[raw], **{**KEY_TEXT, "safe_example": "const iv = crypto.randomBytes(12);"}))
        elif f.language == "java":
            if callee.endswith("MessageDigest.getInstance") and first.upper() in ("MD5", "SHA-1", "SHA1") and PASSWORD.search(context):
                out.append(make_finding(TEST, f, start, end, title=f"{first} used for a password", severity="high", confidence="high",
                                        explanation=f"Line {start} hashes what looks like a password with {first}.",
                                        **{**HASH_TEXT, "safe_example": "String hash = BCrypt.hashpw(password, BCrypt.gensalt(12));"}))
            elif callee.endswith("Cipher.getInstance") and (re.search(r"(?i)^(des|desede|rc4|blowfish)|/ecb/", first) or first.upper() == "AES"):
                out.append(make_finding(TEST, f, start, end, title=f"Weak cipher setting \"{first}\"", severity="high", confidence="high",
                                        explanation=f"Line {start} asks for \"{first}\"" + (", which defaults to ECB mode." if first.upper() == "AES" else "."),
                                        **{**CIPHER_TEXT, "safe_example": 'Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");'}))
    return out


TEST = TestInfo(
    id="weak_crypto",
    name="Weak cryptography",
    checks="MD5 or SHA-1 for passwords, DES, 3DES, RC4, Blowfish, ECB mode, non-cryptographic random numbers for tokens or "
           "passwords, and keys or IVs written into the code.",
    languages="Python (AST); JavaScript, TypeScript, Java (tree-sitter)",
    run=run,
)
