"""Exécute une fonction dans un sous-processus séparé, avec limite de temps et de mémoire.

But : un document piégé (bombe de décompression, PDF malformé) ne peut ni figer ni faire
tomber le processus de l'API ; au pire le sous-processus est tué.

- Temps : le parent attend au plus `timeout_s`, puis tue le sous-processus (toutes plateformes).
- Mémoire :
  * Linux/macOS : resource.setrlimit(RLIMIT_AS) dans le sous-processus ;
  * Windows : Job Object (ProcessMemoryLimit + KILL_ON_JOB_CLOSE) via ctypes, posé AVANT que
    le sous-processus ne commence le travail (il attend un feu vert du parent).
  Si la limite mémoire ne peut pas être posée, on continue avec la seule limite de temps
  (journal d'avertissement) : c'est une défense en profondeur, les limites d'upload restent.
- Le sous-processus démarre en mode « spawn » (pas de fork d'un serveur multi-thread).
"""
from __future__ import annotations

import importlib
import logging
import multiprocessing
import sys
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("qrya.sandbox")

_GO = "go"


@dataclass(frozen=True)
class SandboxLimits:
    timeout_s: float
    memory_mb: int  # 0 = pas de limite mémoire


class SandboxError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# --------------------------------------------------------------------------- sous-processus

def _safe_send(conn, payload) -> None:
    try:
        conn.send(payload)
    except Exception:  # noqa: BLE001 - parent parti ou résultat non sérialisable
        try:
            conn.send(("error", "sandbox_error", "Résultat du traitement non transmissible."))
        except Exception:  # noqa: BLE001
            pass


def _child_main(conn, target: str, args: tuple, memory_bytes: int) -> None:
    try:
        if memory_bytes and sys.platform != "win32":
            import resource

            resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
        if conn.recv() != _GO:
            return
        module_name, func_name = target.split(":")
        func = getattr(importlib.import_module(module_name), func_name)
        _safe_send(conn, ("ok", func(*args)))
    except MemoryError:
        _safe_send(conn, ("error", "memory_limit", "Limite de mémoire du traitement dépassée."))
    except BaseException as exc:  # noqa: BLE001 - tout remonte au parent sous forme de code
        code = getattr(exc, "code", None)
        message = getattr(exc, "message", None)
        _safe_send(conn, ("error", code if isinstance(code, str) else "sandbox_error",
                          message if isinstance(message, str) else f"Erreur du traitement ({type(exc).__name__})."))
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- Windows : Job Object

def _windows_job(pid: int, memory_bytes: int):
    """Place le processus `pid` dans un Job limité en mémoire. Renvoie le handle (à fermer) ou None."""
    import ctypes
    from ctypes import wintypes

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class BASIC_LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class EXTENDED_LIMIT(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC_LIMIT), ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JobObjectExtendedLimitInformation = 9
    PROCESS_SET_QUOTA, PROCESS_TERMINATE = 0x0100, 0x0001

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.SetInformationJobObject.restype = wintypes.BOOL
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.AssignProcessToJobObject.restype = wintypes.BOOL
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = EXTENDED_LIMIT()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    info.ProcessMemoryLimit = memory_bytes
    proc = None
    try:
        if not k32.SetInformationJobObject(job, JobObjectExtendedLimitInformation, ctypes.byref(info),
                                           ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject")
        proc = k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if not proc or not k32.AssignProcessToJobObject(job, proc):
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject")
    except OSError:
        k32.CloseHandle(job)
        raise
    finally:
        if proc:
            k32.CloseHandle(proc)
    return job


def _close_windows_job(job) -> None:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle(job)


# --------------------------------------------------------------------------- parent

def run_isolated(target: str, args: tuple, limits: SandboxLimits) -> Any:
    """Appelle `module:fonction`(*args) dans un sous-processus. Lève SandboxError(code, message)."""
    ctx = multiprocessing.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=True)
    memory_bytes = max(0, limits.memory_mb) * 1024 * 1024
    proc = ctx.Process(target=_child_main, args=(child_conn, target, args, memory_bytes), daemon=True)
    job = None
    proc.start()
    child_conn.close()
    try:
        if memory_bytes and sys.platform == "win32":
            try:
                job = _windows_job(proc.pid, memory_bytes)
            except OSError as exc:
                logger.warning("Limite mémoire Windows non appliquée (%s) : limite de temps seule.", exc)
        parent_conn.send(_GO)
        if not parent_conn.poll(limits.timeout_s):
            raise SandboxError("timeout", f"Le traitement a dépassé la limite de temps ({int(limits.timeout_s)} s).")
        try:
            message = parent_conn.recv()
        except (EOFError, OSError):
            raise SandboxError("resource_limit",
                               "Le traitement a été interrompu (limite de mémoire dépassée ou arrêt anormal).") from None
    except (BrokenPipeError, ConnectionError):
        raise SandboxError("resource_limit", "Le traitement s'est arrêté de façon anormale.") from None
    finally:
        proc.join(timeout=2)
        if proc.is_alive():
            proc.kill()
            proc.join(timeout=5)
        parent_conn.close()
        if job is not None:
            _close_windows_job(job)
    if message[0] == "ok":
        return message[1]
    _, code, text = message
    raise SandboxError(code, text)
