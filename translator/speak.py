"""Windows SAPI via System.Speech. Pause / resume / stop a persistent synthesizer."""
from __future__ import annotations

import base64
import subprocess
import sys
import threading

_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.add_SpeakCompleted({
    param($sender, $e)
    if ($e.Cancelled) { return }
    [Console]::Out.WriteLine('DONE')
    [Console]::Out.Flush()
})
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    if ($line -eq 'QUIT') { break }
    if ($line -eq 'PAUSE') { $s.Pause(); [Console]::Out.WriteLine('PAUSED'); [Console]::Out.Flush(); continue }
    if ($line -eq 'RESUME') { $s.Resume(); [Console]::Out.WriteLine('RESUMED'); [Console]::Out.Flush(); continue }
    if ($line -eq 'STOP') { $s.SpeakAsyncCancelAll(); [Console]::Out.WriteLine('IDLE'); [Console]::Out.Flush(); continue }
    if ($line.StartsWith('SPEAK ')) {
        $text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line.Substring(6)))
        $s.SpeakAsyncCancelAll()
        [void]$s.SpeakAsync($text)
        [Console]::Out.WriteLine('PLAYING')
        [Console]::Out.Flush()
        continue
    }
}
$s.Dispose()
"""

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_state = "idle"
_on_done = None


def playing() -> bool:
    return _state == "playing"


def paused() -> bool:
    return _state == "paused"


def _handle(line: str) -> None:
    global _state, _on_done
    if line == "PLAYING":
        _state = "playing"
        return
    if line == "PAUSED":
        _state = "paused"
        return
    if line == "RESUMED":
        _state = "playing"
        return
    if line in {"DONE", "IDLE"}:
        if _state == "idle":
            return
        _state = "idle"
        cb = _on_done
        _on_done = None
        if cb:
            cb()


def _read() -> None:
    proc = _proc
    if proc is None or proc.stdout is None:
        return
    try:
        for raw in proc.stdout:
            _handle(raw.strip())
    except Exception:
        pass
    if _state != "idle":
        _handle("DONE")


def _ensure() -> subprocess.Popen:
    global _proc
    if _proc is not None and _proc.poll() is None:
        return _proc
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _proc = subprocess.Popen(
        ["powershell", "-NoProfile", "-STA", "-Command", _PS],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        creationflags=flags,
    )
    threading.Thread(target=_read, daemon=True, name="sapi").start()
    return _proc


def _send(line: str) -> None:
    proc = _ensure()
    if proc.stdin is None:
        return
    proc.stdin.write(line + "\n")
    proc.stdin.flush()


def speak(text: str, on_done=None) -> None:
    global _on_done, _state
    source = (text or "").strip()
    if not source:
        return
    payload = base64.b64encode(source.encode("utf-8")).decode("ascii")
    with _lock:
        _on_done = on_done
        _state = "playing"
        _send("SPEAK " + payload)


def pause() -> None:
    global _state
    with _lock:
        if _state == "playing":
            _send("PAUSE")
            _state = "paused"


def resume() -> None:
    global _state
    with _lock:
        if _state == "paused":
            _send("RESUME")
            _state = "playing"


def stop() -> None:
    global _on_done, _state
    with _lock:
        if _state == "idle" and (_proc is None or _proc.poll() is not None):
            return
        _on_done = None
        _state = "idle"
        if _proc is not None and _proc.poll() is None:
            _send("STOP")


def shutdown() -> None:
    global _proc, _state, _on_done
    with _lock:
        _on_done = None
        _state = "idle"
        if _proc is None:
            return
        try:
            if _proc.poll() is None and _proc.stdin:
                _proc.stdin.write("QUIT\n")
                _proc.stdin.flush()
        except Exception:
            pass
        try:
            _proc.kill()
        except Exception:
            pass
        _proc = None


def self_check() -> bool:
    assert callable(speak) and callable(pause) and callable(resume) and callable(stop)
    assert callable(playing) and callable(paused) and callable(shutdown)
    assert sys.platform.startswith("win")
    print("speak self-check ok")
    return True
