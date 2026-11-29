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
    data = {"v": round(vol.GetMasterVolumeLevelScalar() * 100), "m": int(vol.GetMute())}
    return json.dumps(data).encode()


def press(vk):
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)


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
