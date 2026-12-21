# Instala a ferramenta de cortes do acervo (uma vez). Rode dentro de Desktop\robo-motion-rg:  .\pc\cortes\instalar_cortes.ps1
python -m pip install --user --quiet --upgrade faster-whisper imageio-ffmpeg
Write-Host "PRONTO. Para usar (na pasta Desktop\robo-motion-rg):" -ForegroundColor Green
Write-Host '  python pc\cortes\cortes.py transcrever --limite 3      (teste com 3 videos)'
Write-Host '  python pc\cortes\cortes.py propor'
Write-Host '  python pc\cortes\cortes.py fila'
Write-Host '  python pc\cortes\cortes.py cortar'
