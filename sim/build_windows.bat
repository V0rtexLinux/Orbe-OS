@echo off
REM Compila o firmware REAL (firmware\orbe_screen_bridge\orbe_screen_bridge.ino) como DLL nativa no Windows.
REM Requer MinGW-w64 (g++) ou MSVC (cl) no PATH.
cd /d "%~dp0"
where g++ >nul 2>&1
if %errorlevel%==0 (
  echo Compilando orbe_eyes_native.dll com g++...
  g++ -O2 -shared -std=c++17 -DORBE_HOST_SIM -I. -I..\firmware\orbe_screen_bridge orbe_eyes_native.cpp -o orbe_eyes_native.dll
  if %errorlevel%==0 (
    echo OK: sim\orbe_eyes_native.dll gerado com a engine C++ real do ESP32-S3!
    exit /b 0
  )
)
where cl >nul 2>&1
if %errorlevel%==0 (
  echo Compilando orbe_eyes_native.dll com MSVC cl...
  cl /O2 /LD /std:c++17 /DORBE_HOST_SIM /I. /I..\firmware\orbe_screen_bridge orbe_eyes_native.cpp /Fe:orbe_eyes_native.dll
  exit /b %errorlevel%
)
echo ERRO: Nenhum compilador C++ (g++ ou cl) encontrado no PATH.
echo O simulador ainda funciona com fallback Python, ou instale MinGW-w64 (winget install BrechtSanders.WinLibs.POSIX.UCRT).
exit /b 1
