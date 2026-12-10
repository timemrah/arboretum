; Windows installer of Arboretum (D89), built by tools/windows/build.py:
;   makensis -DVERSION=0.2.0 -DSRCDIR=<PyInstaller folder> -DICON=<.ico> -DOUTFILE=<exe> installer.nsi
; Per user, no admin rights: the app goes to %LOCALAPPDATA%\Programs\Arboretum,
; registry entries to HKCU only. Install and uninstall touch only the app's
; own files; settings, logins and the user's projects are never removed.

Unicode true
SetCompressor /SOLID lzma
RequestExecutionLevel user

!define APPNAME "Arboretum"
!define APPID "io.github.timemrah.Arboretum"
!define FILETYPE "io.github.timemrah.Arboretum.tree"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPID}"

Name "${APPNAME} ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${APPNAME}"
BrandingText "${APPNAME} ${VERSION}"

!include "MUI2.nsh"
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APPNAME}.exe"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Turkish"

Section "Install"
  ; An update replaces the previous version's files. _internal holds only
  ; what the build put there; nothing of the user's lives in this folder.
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "${SRCDIR}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\${APPNAME}.lnk" "$INSTDIR\${APPNAME}.exe"

  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "Arboretum contributors"
  WriteRegStr HKCU "${UNINSTKEY}" "URLInfoAbout" "https://github.com/timemrah/arboretum"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\${APPNAME}.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1

  ; Double-clicking a tree file opens it in Arboretum (D15).
  WriteRegStr HKCU "Software\Classes\.arboretum" "" "${FILETYPE}"
  WriteRegStr HKCU "Software\Classes\${FILETYPE}" "" "Arboretum tree file"
  WriteRegStr HKCU "Software\Classes\${FILETYPE}\DefaultIcon" "" "$INSTDIR\${APPNAME}.exe,0"
  WriteRegStr HKCU "Software\Classes\${FILETYPE}\shell\open\command" "" '"$INSTDIR\${APPNAME}.exe" "%1"'
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\${APPNAME}.lnk"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\${APPNAME}.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"            ; only if empty: anything else put there stays

  DeleteRegKey HKCU "${UNINSTKEY}"
  ReadRegStr $0 HKCU "Software\Classes\.arboretum" ""
  StrCmp $0 "${FILETYPE}" 0 +2
    DeleteRegKey HKCU "Software\Classes\.arboretum"
  DeleteRegKey HKCU "Software\Classes\${FILETYPE}"
  ; Start at login would point at the removed app; the value name is ours.
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${APPID}"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd
