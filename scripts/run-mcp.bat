@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "PROJECT_DIR=%SCRIPT_DIR%.."
set "JAR_PATH=%PROJECT_DIR%\target\java-debug-mcp-0.1.0-SNAPSHOT-all.jar"

set "JAVA_EXE=D:\sec_software\jdks\jdk-17.0.6\bin\java.exe"


cd /d "%PROJECT_DIR%"
"%JAVA_EXE%" --add-modules jdk.jdi,jdk.compiler -jar "%JAR_PATH%"
