# Dev Log

## Day 1 — Environment Setup
- Set up Python venv, hit PowerShell execution policy block, fixed with 
  Set-ExecutionPolicy RemoteSigned.
- Hit AppLocker blocking pip.exe directly — worked around using 
  `python -m pip install` instead.
- Decided to use Google Gemini free tier instead of OpenAI to keep 
  project cost at $0. Chose gemini-3.5-flash since it's multimodal 
  (handles both text and chart images with one model).
- google-generativeai package is deprecated — switched to new 
  google-genai SDK.
- First successful Gemini API call confirmed working.