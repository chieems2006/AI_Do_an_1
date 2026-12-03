@echo off
rem Chay trang web MSA (Streamlit): Cua hang + review CRUD + hoi dap RAG + tro ly.
rem   CHAY_WEB.bat        chi mo tren may nay  -> http://localhost:8501
rem   CHAY_WEB.bat lan    cho may khac CUNG MANG LAN truy cap (khong co dang nhap: ai vao duoc deu sua duoc review)
rem   CHAY_WEB.bat mock   Gemini gia lap - khong ton quota (ket hop: CHAY_WEB.bat lan mock)
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [LOI] Chua co moi truong ao .venv - xem README muc "Cach chay demo".
  goto :fail
)
set "PYTHONUTF8=1"
if not defined HF_HUB_OFFLINE set "HF_HUB_OFFLINE=1"
set "ADDR=localhost"
set "MSA_LLM_MOCK="
for %%A in (%*) do (
  if /i "%%~A"=="lan" set "ADDR=0.0.0.0"
  if /i "%%~A"=="mock" set "MSA_LLM_MOCK=1"
)
if "%ADDR%"=="0.0.0.0" (
  echo Mo cho mang LAN. Cac ban trong nhom vao: http://^<IP may nay^>:8501
  for /f "tokens=2 delims=:" %%I in ('ipconfig ^| findstr /c:"IPv4"') do echo     http://%%I:8501
  echo Luu y: khong co dang nhap - chi dung trong mang tin cay.
)
if defined MSA_LLM_MOCK echo Che do Gemini GIA LAP.
"%PY%" -m streamlit run app\main.py --server.address %ADDR% --server.port 8501
exit /b %errorlevel%
:fail
if not "%MSA_NO_PAUSE%"=="1" pause
exit /b 1
