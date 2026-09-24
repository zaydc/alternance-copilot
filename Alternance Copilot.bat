@echo off
REM Lance l'interface web d'Alternance Copilot (ferme cette fenetre pour arreter)
cd /d "%~dp0"
REM python -m streamlit plutot que streamlit.exe : ce lanceur non signe est bloque par Device Guard
".venv\Scripts\python.exe" -m streamlit run app.py
pause
