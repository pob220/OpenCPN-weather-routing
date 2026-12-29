Unicode true
RequestExecutionLevel highest
OutFile "probe.exe"
!addincludedir "..\..\buildwin\NSIS_Unicode\Include"
!addplugindir "..\..\buildwin\NSIS_Unicode\Plugins"
!include UAC.nsh
!macro trace point
  GetErrorLevel $9
  FileOpen $8 "$EXEDIR\probe.log" a
  FileSeek $8 0 END
  FileWrite $8 "${point} errorlevel=$9 status=$0 mode=$1 child=$2 admin=$3$\r$\n"
  FileClose $8
!macroend
Function .onInit
  !insertmacro trace init
  ${IfNot} ${UAC_IsInnerInstance}
    !insertmacro trace outer
  ${EndIf}
  !insertmacro UAC_RunElevated
  !insertmacro trace elevated
  ${If} $0 != 0
    Quit
  ${EndIf}
  ${If} $1 = 1
    Quit
  ${EndIf}
  ${If} $3 = 0
    Quit
  ${EndIf}
  !ifdef RESTORE
    SetErrorLevel -1
  !endif
  !insertmacro trace ready
FunctionEnd
Section
  !insertmacro trace section
  !ifdef FAIL
    Abort
  !endif
SectionEnd
Function .onInstSuccess
  !insertmacro trace success
FunctionEnd
Function .onInstFailed
  !insertmacro trace failure
FunctionEnd
