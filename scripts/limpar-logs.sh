#!/usr/bin/env bash
# Mantém a cauda dos próprios logs sem copiar/truncar um inode ativo.
# O serviço escreve em O_APPEND. No ext4, collapse-range remove apenas
# o prefixo alinhado, preservando a cauda e o inode dos descritores abertos.
# Se a operação não for suportada ou houver escritor sem O_APPEND, adia:
# nunca usa copytruncate (pode perder linhas escritas entre cópia e truncate).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec python3 - "$ROOT" <<'PY'
import fcntl
import os
from pathlib import Path
import stat
import subprocess
import sys

root = Path(sys.argv[1])
keep = max(1, int(os.environ.get("COZMO_LOG_KEEP_LINES", "12000")))
keep_guardian = max(1, int(os.environ.get("COZMO_GUARDIAN_LOG_KEEP_LINES", "3000")))
chunk_size = 65536


def cortar_antes_da_cauda(fd, size, keep_lines):
    """Calcula início conservador das últimas N linhas, sem ler o log inteiro."""
    remaining = keep_lines + 1
    pos = size
    while pos > 0:
        start = max(0, pos - chunk_size)
        data = os.pread(fd, pos - start, start)
        if len(data) != pos - start:
            raise OSError("log mudou de tamanho durante a leitura")
        n = data.count(b"\n")
        if n >= remaining:
            i = len(data)
            for _ in range(remaining):
                i = data.rfind(b"\n", 0, i)
            return start + i + 1
        remaining -= n
        pos = start
    return 0


def verificar_descritores(fd):
    """Recusa escritores identificáveis sem O_APPEND; só lê metadados /proc."""
    alvo = os.fstat(fd)
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit() or int(proc.name) == os.getpid():
            continue
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            descriptors = list((proc / "fd").iterdir())
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        for desc in descriptors:
            try:
                info = desc.stat()
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
            if (info.st_dev, info.st_ino) != (alvo.st_dev, alvo.st_ino):
                continue
            try:
                flags_line = next(
                    v for v in (proc / "fdinfo" / desc.name).read_text().splitlines()
                    if v.startswith("flags:")
                )
                flags = int(flags_line.split()[1], 8)
            except (FileNotFoundError, ProcessLookupError):
                continue
            except (PermissionError, StopIteration, ValueError):
                return False
            if (flags & os.O_ACCMODE) != os.O_RDONLY and not (flags & os.O_APPEND):
                return False
    return True


def manter(path, linhas, minimo):
    try:
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return "ausente"
    except OSError as exc:
        print(f"{path.name}: adiado ({exc.strerror})")
        return "adiado"
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            print(f"{path.name}: adiado (não é arquivo regular)")
            return "adiado"
        if info.st_size < minimo:
            return "inalterado"
        boundary = cortar_antes_da_cauda(fd, info.st_size, linhas)
        alignment = os.fstatvfs(fd).f_frsize
        length = boundary // alignment * alignment
        if length <= 0:
            return "inalterado"
        if not verificar_descritores(fd):
            print(f"{path.name}: adiado (descritor escritor sem O_APPEND ou desconhecido)")
            return "adiado"
        atual = path.stat(follow_symlinks=False)
        if (atual.st_dev, atual.st_ino) != (info.st_dev, info.st_ino):
            print(f"{path.name}: adiado (inode mudou)")
            return "adiado"
        # O kernel serializa a operação de remoção de prefixo com os appends.
        # Alinhamento PARA BAIXO garante conservar pelo menos N linhas e
        # qualquer linha nova anexada durante a leitura/remoção.
        result = subprocess.run(
            [
                "fallocate", "--collapse-range", "--offset", "0",
                "--length", str(length), f"/proc/self/fd/{fd}",
            ],
            pass_fds=(fd,),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode:
            print(f"{path.name}: adiado (collapse-range indisponível; arquivo preservado)")
            return "adiado"
        print(f"{path.name}: removidos {length} bytes antigos, mantidas >= {linhas} linhas recentes")
        return "limpo"
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"{path.name}: adiado ({type(exc).__name__})")
        return "adiado"
    finally:
        os.close(fd)


resultados = [
    manter(root / "cozmo-companion.log", keep, 5 * 1024 * 1024),
    manter(root / "guardian.log", keep_guardian, 256 * 1024),
]
resumo = ", ".join(f"{nome}={resultados.count(nome)}" for nome in ("limpo", "inalterado", "ausente", "adiado"))
print(f"Manutenção de logs: {resumo}")
sys.exit(2 if "adiado" in resultados else 0)
PY
