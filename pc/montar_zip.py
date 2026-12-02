"""Monta o Smart-Lotus-PC.zip (o download do final do site) com os arquivos desta pasta.
Rode depois de mudar algo aqui:  python pc/montar_zip.py
"""
import os
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
SAIDA = os.path.join(AQUI, "..", "Smart-Lotus-PC.zip")
ARQUIVOS = ["iniciar.bat", "requirements.txt", "smart_lotus_pc.py", "LEIA-ME.txt"]

with zipfile.ZipFile(SAIDA, "w", zipfile.ZIP_DEFLATED) as z:
    for nome in ARQUIVOS:
        z.write(os.path.join(AQUI, nome), "Smart Lotus PC/" + nome)
print("ok:", os.path.normpath(SAIDA))
