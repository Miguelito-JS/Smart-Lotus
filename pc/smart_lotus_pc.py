"""
Smart Lotus PC - deixa o app Smart Lotus controlar o som do Windows pelo Bluetooth.

O PC vira um "aparelho Bluetooth" (servidor GATT) com dois canais:
  - CMD   (o app escreve): comandos em texto, ex.: "vol:40", "mute:1", "play", "next", "prev"
  - STATE (o app lê/escuta): estado atual em JSON, ex.: {"v": 40, "m": 0}

Rodar:  python smart_lotus_pc.py   (ou dois cliques no iniciar.bat)
"""
import asyncio
import ctypes
import json
import threading

import importlib.util
import os

import comtypes


def corrigir_bless():
    """O winrt 3.x dá um nome próprio para cada versão de um método do Windows:
    StartAdvertising(parametros) virou start_advertising_with_parameters.
    O bless ainda chama start_advertising(parametros) e dá "Invalid parameter count".
    Aqui ajustamos o arquivo instalado do bless uma vez (antes de importar)."""
    spec = importlib.util.find_spec("bless")
    if not spec or not spec.origin:
        return
    alvo = os.path.join(os.path.dirname(spec.origin), "backends", "winrt", "server.py")
    try:
        with open(alvo, encoding="utf-8") as f:
            codigo = f.read()
    except OSError:
        return
    velho = "service_provider.start_advertising(adv_parameters)"
    novo = ('(getattr(service_provider, "start_advertising_with_parameters", None)'
            ' or service_provider.start_advertising)(adv_parameters)')
    if velho in codigo:
        with open(alvo, "w", encoding="utf-8") as f:
            f.write(codigo.replace(velho, novo))
        print("bless ajustado para o winrt novo.")


corrigir_bless()

from bless import (
    BlessServer,
    GATTAttributePermissions,
    GATTCharacteristicProperties,
)
from pycaw.pycaw import AudioUtilities

# mesmos UUIDs que estão no index.html
SVC = "7d2a0001-5b6e-4c1a-9e3f-1a2b3c4d5e6f"
CMD = "7d2a0002-5b6e-4c1a-9e3f-1a2b3c4d5e6f"
STATE = "7d2a0003-5b6e-4c1a-9e3f-1a2b3c4d5e6f"

# teclas de mídia do Windows (funcionam no Spotify, YouTube, etc.)
VK = {"play": 0xB3, "next": 0xB0, "prev": 0xB1}

# nomes dos botões de pular (YouTube, Netflix, Crunchyroll, Disney+, Prime, Max...)
# (ignora "Pular navegação" / "Skip navigation" / "Pular para o conteúdo", que são de acessibilidade)
SKIP_RE = (r"(?i)^\s*(pular|ignorar|skip|saltar)\b(?!.*(navega|navigation|conte[uú]do|content|main))"
           r"|pular (an[uú]ncio|abertura|introdu|resumo|recap)"
           r"|skip (ad|intro|recap|credits)")

# botão de próximo episódio (Netflix, Crunchyroll, Disney+, Prime, Max, YouTube "Próximo")
NEXT_RE = (r"(?i)pr[oó]ximo epis[oó]dio|next episode|pr[oó]x\. epis|assistir (o )?pr[oó]ximo"
           r"|play next|^\s*pr[oó]xim[oa]\b|^\s*next\b(?!.*(slide|page|p[aá]gina))")

# botão de episódio anterior (Crunchyroll, Prime, Max e outros que têm)
PREV_RE = (r"(?i)epis[oó]dio anterior|previous episode|ep\. anterior"
           r"|^\s*anterior\b|^\s*previous\b(?!.*(slide|page|p[aá]gina))")

_result = {"k": 0, "r": ""}

VK_LEFT, VK_RIGHT, VK_SHIFT, VK_ALT = 0x25, 0x27, 0x10, 0x12

_local = threading.local()


def endpoint():
    """Controle de volume da saída de som padrão (um por thread, por causa do COM)."""
    if not getattr(_local, "vol", None):
        comtypes.CoInitialize()
        spk = AudioUtilities.GetSpeakers()
        if hasattr(spk, "EndpointVolume"):  # pycaw novo
            _local.vol = spk.EndpointVolume
        else:  # pycaw antigo
            from ctypes import POINTER, cast
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import IAudioEndpointVolume
            iface = spk.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            _local.vol = cast(iface, POINTER(IAudioEndpointVolume))
    return _local.vol


def state_bytes():
    vol = endpoint()
    data = {"v": round(vol.GetMasterVolumeLevelScalar() * 100), "m": int(vol.GetMute()),
            "k": _result["k"], "r": _result["r"]}
    return json.dumps(data).encode()


def press(vk):
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)


def janela_da_frente():
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def tecla(vk, shift=False, alt=False):
    user32 = ctypes.windll.user32
    ext = 1 if vk in (VK_LEFT, VK_RIGHT) else 0  # setas precisam da flag de tecla estendida
    mods = ([VK_SHIFT] if shift else []) + ([VK_ALT] if alt else [])
    for m in mods:
        user32.keybd_event(m, 0, 0, 0)
    user32.keybd_event(vk, 0, ext, 0)
    user32.keybd_event(vk, 0, ext | 2, 0)
    for m in reversed(mods):
        user32.keybd_event(m, 0, 2, 0)


def pular_segundos(frente):
    """+10s / -10s no player que está na frente.
    YouTube: L e J pulam 10s (as setas só 5s). Netflix, Prime, Disney+, Crunchyroll: setas = 10s."""
    titulo = janela_da_frente()
    if "youtube" in titulo.lower():
        tecla(ord("L") if frente else ord("J"))
    else:
        tecla(VK_RIGHT if frente else VK_LEFT)


def proximo_episodio():
    r = clicar_botao(NEXT_RE, "próximo")
    if r.startswith("cliquei"):
        return r
    if "youtube" in janela_da_frente().lower():
        tecla(ord("N"), shift=True)  # atalho do YouTube para o próximo vídeo
        return "próximo vídeo do YouTube"
    return "não achei botão de próximo episódio"


def episodio_anterior():
    r = clicar_botao(PREV_RE, "episódio anterior")
    if r.startswith("cliquei"):
        return r
    if "youtube" in janela_da_frente().lower():
        tecla(ord("P"), shift=True)  # vídeo anterior da playlist no YouTube
        return "vídeo anterior do YouTube"
    # Netflix e outros não têm botão de voltar episódio: volta a página do navegador
    tecla(VK_LEFT, alt=True)
    return "voltei para a página anterior"


def skip_button():
    r = clicar_botao(SKIP_RE, "pular")
    return r.replace("cliquei", "pulei", 1) if r.startswith("cliquei") else "não achei botão de pular na tela"


def clicar_botao(regex, oque):
    """Procura um botão pelo nome na janela da frente (e depois nas do Chrome/Edge/Brave)
    e clica nele, como se fosse você."""
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread(debug=False):
        janelas = []
        frente = auto.GetForegroundControl()
        if frente:
            janelas.append(frente.GetTopLevelControl() or frente)
        for w in auto.GetRootControl().GetChildren():
            if w.ClassName == "Chrome_WidgetWin_1" and w not in janelas:
                janelas.append(w)
        for _ in range(2):  # na 1ª vez o Chrome às vezes ainda está montando a acessibilidade
            for w in janelas:
                btn = w.ButtonControl(searchDepth=60, RegexName=regex)
                if btn.Exists(maxSearchSeconds=0.6, searchIntervalSeconds=0.2):
                    nome = btn.Name.strip()
                    try:
                        btn.GetInvokePattern().Invoke()
                    except Exception:  # noqa: BLE001
                        btn.Click(simulateMove=False)
                    return "cliquei: " + nome
        return "não achei botão de " + oque


def run_command(text):
    vol = endpoint()
    if text.startswith("vol:"):
        v = max(0, min(100, int(float(text[4:]))))
        vol.SetMasterVolumeLevelScalar(v / 100, None)
        if v > 0 and vol.GetMute():
            vol.SetMute(0, None)
    elif text.startswith("mute:"):
        vol.SetMute(1 if text[5:] == "1" else 0, None)
    elif text in VK:
        press(VK[text])
    elif text == "skip":
        _result["r"] = skip_button()
        _result["k"] += 1
        print(_result["r"])
    elif text == "nextep":
        _result["r"] = proximo_episodio()
        _result["k"] += 1
        print(_result["r"])
    elif text == "prevep":
        _result["r"] = episodio_anterior()
        _result["k"] += 1
        print(_result["r"])
    elif text == "fwd":
        pular_segundos(True)
    elif text == "back":
        pular_segundos(False)
    else:
        print("comando desconhecido:", text)


async def main():
    loop = asyncio.get_running_loop()
    server = BlessServer(name="Smart Lotus PC", loop=loop)

    def push_state():
        ch = server.get_characteristic(STATE)
        ch.value = bytearray(state_bytes())
        server.update_value(SVC, STATE)

    def char_of(c):
        # o bless novo pode mandar o objeto ou só o UUID
        return server.get_characteristic(c) if isinstance(c, str) else c

    def on_read(characteristic, *args, **kwargs):
        characteristic = char_of(characteristic)
        if str(characteristic.uuid).lower() == STATE:
            characteristic.value = bytearray(state_bytes())
        return characteristic.value

    def on_write(characteristic, value, *args, **kwargs):
        text = bytes(value).decode(errors="ignore").strip()
        print("recebido:", text)
        try:
            run_command(text)
        except Exception as e:  # noqa: BLE001
            print("erro:", e)
        loop.call_soon_threadsafe(push_state)

    # nome mudou entre versões do bless: "writeable" (antigo) e "writable" (novo)
    PERM_W = getattr(GATTAttributePermissions, "writable", None) or getattr(GATTAttributePermissions, "writeable")
    PERM_R = GATTAttributePermissions.readable

    server.read_request_func = on_read
    server.write_request_func = on_write

    await server.add_new_service(SVC)
    await server.add_new_characteristic(
        SVC, CMD,
        GATTCharacteristicProperties.write | GATTCharacteristicProperties.write_without_response,
        None,
        PERM_W,
    )
    await server.add_new_characteristic(
        SVC, STATE,
        GATTCharacteristicProperties.read | GATTCharacteristicProperties.notify,
        bytearray(state_bytes()),
        PERM_R,
    )
    await server.start()
    print("Smart Lotus PC ligado! Abra o app e toque em 'Conectar PC'.")
    print("Deixe esta janela aberta. Para sair: Ctrl+C")

    # se você mudar o volume no próprio PC, o app acompanha
    last = None
    while True:
        await asyncio.sleep(1)
        try:
            now = state_bytes()
            if now != last:
                last = now
                push_state()
        except Exception as e:  # noqa: BLE001
            print("erro lendo volume:", e)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
