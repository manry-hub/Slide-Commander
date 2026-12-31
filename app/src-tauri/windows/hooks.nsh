; SlideCommander NSIS installer hooks
; Adds a Windows Firewall inbound rule scoped to slidecommander.exe (so any port works).

!macro NSIS_HOOK_POSTINSTALL
  DetailPrint "Configuring Windows Firewall rule for SlideCommander..."
  nsExec::ExecToLog 'netsh advfirewall firewall delete rule name="SlideCommander"'
  nsExec::ExecToLog 'netsh advfirewall firewall add rule name="SlideCommander" dir=in action=allow program="$INSTDIR\slidecommander.exe" enable=yes profile=private,public protocol=TCP'
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  DetailPrint "Removing Windows Firewall rule for SlideCommander..."
  nsExec::ExecToLog 'netsh advfirewall firewall delete rule name="SlideCommander"'
!macroend
