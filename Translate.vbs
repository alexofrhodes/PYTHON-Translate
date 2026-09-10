' Silent GUI launcher — no console window.
' Double-click this, or use Translate.cmd menu option 1.
Option Explicit
Dim sh, fso, dir, launcher
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir

' Prefer pyw (no console). Style 1 keeps the Tk window visible.
If sh.Run("cmd /c where pyw >nul 2>&1", 0, True) = 0 Then
  launcher = "pyw -3.12 -m translator gui"
Else
  launcher = "py -3.12 -m translator gui"
End If

On Error Resume Next
sh.Run launcher, 1, False
If Err.Number <> 0 Then
  MsgBox "Could not start PYTHON-Translate." & vbCrLf & vbCrLf & _
    "Need Python 3.12 and deps:" & vbCrLf & _
    "  py -3.12 -m pip install -r requirements.txt" & vbCrLf & vbCrLf & _
    "Or run Translate.cmd for a guided menu.", _
    vbCritical, "PYTHON-Translate"
  WScript.Quit 1
End If
