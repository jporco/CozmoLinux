#!/usr/bin/env python3
"""Prepara efeitos opcionais dos assets já presentes localmente; não baixa nem distribui áudio."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

ASSETS = {
    'PetAlegria1': 290700882,
    'PetAlegria2': 350617952,
    'PetAlegria3': 570394428,
    'PetRisada1': 1015679829,
    'PetRisada2': 600228449,
    'PetRisada3': 577426406,
    'PetSurpresa1': 709811302,
    'PetSurpresa2': 273641504,
    'PetSurpresa3': 190418019,
    'PetCurioso1': 622101131,
    'PetCurioso2': 69722921,
    'PetCurioso3': 90610061,
    'PetIdeia1': 169941371,
    'PetIdeia2': 113791572,
    'PetIdeia3': 387525464,
    'PetSoluco1': 743813478,
    'PetSoluco2': 400881024,
    'PetSoluco3': 359960214,
    'PetEmpolgado1': 632400185,
    'PetEmpolgado2': 390641176,
    'PetDesconfiado1': 183231139,
    'PetDesconfiado2': 153899119,
    'PetResmungo1': 19339156,
    'PetResmungo2': 841866194,
    'PetSuspiro1': 342975416,
    'PetSuspiro2': 1014801157,
    'WakeRonquinho1': 97457071,
    'WakeRonquinho2': 254543094,
    'WakeAcordar1': 528977190,
    'WakeAcordar2': 785014942,
    'WakeEspreguica1': 640858642,
    'WakeEspreguica2': 195253054,
    'CodeLabSquint1': 69722921,
    'CodeLabAmazed': 273641504,
    'CodeLabHappy': 111287277,
    'Hiccup': 371340007,
    'Ronco1': 404501332,
    'Ronco2': 215103397,
    'Ronco3': 302029901,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path.home() / ".pycozmo/assets/cozmo_resources/sound/English(US)")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "data/sons-anki")
    parser.add_argument("--decoder", default="vgmstream-cli")
    parser.add_argument("--replace", action="store_true", help="Substitui WAVs locais existentes")
    args = parser.parse_args()
    for cmd in (args.decoder, "ffmpeg"):
        if not shutil.which(cmd):
            parser.error(f"Executável não encontrado: {cmd}")
    if not args.assets.is_dir():
        parser.error("Diretório local de assets não encontrado; informe --assets.")
    args.output.mkdir(parents=True, exist_ok=True)
    missing = []
    for name, asset_id in ASSETS.items():
        target = args.output / f"{name}.wav"
        if target.exists() and not args.replace:
            continue
        source = args.assets / f"{asset_id}.wem"
        if not source.is_file():
            missing.append(name)
            continue
        limit = 0.74 if name.startswith("Ronco") else 0.72 if name.startswith("Wake") else 0.60 if name.startswith("Pet") else 0.30
        try:
            with tempfile.TemporaryDirectory(prefix=".cozmo-som-", dir=args.output) as tmp:
                original, converted = Path(tmp) / "original.wav", Path(tmp) / "convertido.wav"
                subprocess.run([args.decoder, "-o", str(original), str(source)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
                with wave.open(str(original), "rb") as wav:
                    duration = min(limit, wav.getnframes() / wav.getframerate())
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(original), "-t", str(duration), "-af", f"afade=t=out:st={max(0, duration - 0.04):.6f}:d=0.04", "-ac", "1", "-ar", "22050", "-c:a", "pcm_s16le", str(converted)], check=True, timeout=30)
                os.chmod(converted, 0o600)
                os.replace(converted, target)
            print(f"OK {name}")
        except (OSError, EOFError, wave.Error, subprocess.SubprocessError) as exc:
            print(f"Ignorado {name}: {exc}")
            missing.append(name)
    if missing:
        print("Não preparados (opcionais; OLED funciona sem áudio): " + ", ".join(missing))
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
