@echo off
rem The launcher of the electron_app rule (defs.bzl) for Bazel on Windows.
rem `bazel run` supplies the arguments for the app.
rem
rem This file has no label, because cmd.exe can fail to find a label in a file
rem with Unix line ends.
setlocal DisableDelayedExpansion

rem The runfiles manifest has the real path of each file. Electron must run
rem from the real directory of the extracted archive.
set "launcher_version_file="
set "launcher_app="
for %%M in ("%~f0.runfiles_manifest" "%~f0.runfiles\MANIFEST" "%RUNFILES_MANIFEST_FILE%") do (
    if not defined launcher_app if exist "%%~M" (
        for /f "usebackq tokens=1,*" %%A in (`%SystemRoot%\System32\findstr.exe /b /l /c:"{{VERSION_FILE}} " /c:"{{APP}} " "%%~M"`) do (
            if "%%A"=="{{VERSION_FILE}}" set "launcher_version_file=%%B"
            if "%%A"=="{{APP}}" set "launcher_app=%%B"
        )
    )
)
if not defined launcher_version_file echo ERROR: start this program with 'bazel run' 1>&2 & exit /b 1
if not defined launcher_app echo ERROR: start this program with 'bazel run' 1>&2 & exit /b 1

for %%F in ("%launcher_version_file%") do set "launcher_electron=%%~dpFelectron.exe"
for %%F in ("%launcher_app%") do set "launcher_app=%%~fF"
if not exist "%launcher_electron%" echo ERROR: there is no Electron program in the directory of "%launcher_version_file%" 1>&2 & exit /b 1

"%launcher_electron%" "%launcher_app%" %*
exit /b %ERRORLEVEL%
