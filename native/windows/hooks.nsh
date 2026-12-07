!macro KillFleetProcesses
  DetailPrint "Stopping Inkscape MCP processes for this installation..."

  ; Never kill by image name alone (issue #15): `taskkill /F /IM
  ; inkscape-mcp-backend.exe` also kills the long-lived *stdio* backend that other
  ; MCP clients (Claude Desktop, editors, CI) start from their own copy of the
  ; same exe. Those clients lose their server on every install/upgrade here.
  ;
  ; Narrowing rule: the GUI app is unique by name (`inkscape-mcp-native.exe`), and
  ; the HTTP backend is identified by the port it owns (11028). A stdio backend
  ; never binds that port, so it survives.
  ;
  ; Why a .ps1 file instead of an inline -Command: an inline pipeline with
  ; Where-Object / quotes gets mangled by ExecWait argument passing (exit 1, no
  ; effect), and process .Path is NULL inside the installer's PowerShell context,
  ; so path-based filtering is not an option here either.
  InitPluginsDir
  FileOpen $9 "$PLUGINSDIR\stop-own.ps1" w
  FileWrite $9 "Get-Process inkscape-mcp-native -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue$\r$\n"
  FileWrite $9 "Get-NetTCPConnection -LocalPort 11028 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $$_.OwningProcess -Force -ErrorAction SilentlyContinue }$\r$\n"
  FileWrite $9 "exit 0$\r$\n"
  FileClose $9
  ExecWait 'powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\stop-own.ps1"' $0
  DetailPrint "process cleanup exit: $0"

  ; Give Windows a moment to release file handles and the backend port.
  Sleep 1500
!macroend

!macro UninstallPrevious
  DetailPrint "Checking for previous installation..."
  ; Check current user first, then machine
  !if "${INSTALLMODE}" == "currentUser"
    ReadRegStr $R0 HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\${IDENTIFIER}" "UninstallString"
  !else
    ReadRegStr $R0 HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${IDENTIFIER}" "UninstallString"
  !endif

  ${If} $R0 != ""
    DetailPrint "Found previous installation at $R0"
    ; Run old uninstaller silently, wait for it
    ExecWait '"$R0" /S' $0
    DetailPrint "Previous uninstall exit code: $0"
    Sleep 1500
  ${EndIf}
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro KillFleetProcesses
  !insertmacro UninstallPrevious
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro KillFleetProcesses
!macroend
