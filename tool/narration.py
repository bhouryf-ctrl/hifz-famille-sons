"""Enregistre le narrateur en arabe simple, sourate par sourate.

Usage : python narration.py VOIX INDICE NOMBRE SORTIE
  VOIX   : homme (ar-SA-HamedNeural) ou femme (ar-SA-ZariyahNeural)
  INDICE / NOMBRE : ce lot parmi NOMBRE lots de sourates, de taille équilibrée

Pour chaque sourate, deux fichiers :
  lecons-VOIX-SSS.mp3       les enseignements d'Al-Mukhtasar (texte arabe original),
                            dans l'ordre des pages du Mushaf
  explications-VOIX-SSS.mp3 l'explication d'Al-Muyassar de chaque verset (numérotation de Hafs)
et SORTIE/minutage.json : où commence et finit chaque passage, en millisecondes.
Les textes sont lus tels quels : rien n'est ajouté ni modifié.
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

import edge_tts

VOICES = {"homme": "ar-SA-HamedNeural", "femme": "ar-SA-ZariyahNeural"}
RATE = "-8%"
SR = 24000
GAP = 0.45  # secondes de silence entre deux passages

voice, shard, shards, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
out.mkdir(parents=True, exist_ok=True)
data = Path(__file__).resolve().parent.parent / "data"
teachings = json.loads((data / "teachings.json").read_text(encoding="utf-8"))
muyassar = json.loads((data / "ar_muyassar.json").read_text(encoding="utf-8"))


def items_for(surah):
    lessons, seen = [], set()
    for _page, ranges, its in teachings["pages"]:
        if any(s == surah for s, _a, _b in ranges):
            for i, ar, _fr in its:
                if ar.strip() and i not in seen:
                    seen.add(i)
                    lessons.append((i, ar.strip()))
    expl = [(h + 1, t.strip()) for h, t in enumerate(muyassar["suras"][surah - 1]) if t.strip()]
    return lessons, expl


def weight(surah):
    lessons, expl = items_for(surah)
    return sum(len(t) for _, t in lessons) + sum(len(t) for _, t in expl)


# Lots équilibrés : la plus grosse sourate d'abord, dans le lot le plus léger.
loads = [[0, []] for _ in range(shards)]
for s in sorted(range(1, 115), key=weight, reverse=True):
    lot = min(loads, key=lambda x: x[0])
    lot[0] += weight(s)
    lot[1].append(s)
mine = sorted(loads[shard][1])
print("sourates :", mine, flush=True)


async def synth(text, path, sem):
    async with sem:
        for attempt in range(8):
            try:
                # Une connexion qui ne répond plus ne doit pas bloquer tout le lot.
                await asyncio.wait_for(
                    edge_tts.Communicate(text, VOICES[voice], rate=RATE).save(str(path)), timeout=180)
                if path.exists() and path.stat().st_size > 2000:
                    return
            except Exception as e:  # noqa: BLE001
                print("  nouvel essai :", e, flush=True)
            await asyncio.sleep(4 * (attempt + 1))
        raise RuntimeError(f"échec : {text[:50]}")


def decode(path):
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True, check=True).stdout


async def build(kind, surah, items, tmp):
    sem = asyncio.Semaphore(3)
    paths = [tmp / f"{kind}_{surah}_{k}.mp3" for k, _ in items]
    await asyncio.gather(*(synth(t, p, sem) for (_, t), p in zip(items, paths)))
    gap = b"\0\0" * int(SR * GAP)
    raw = tmp / f"{kind}_{surah}.pcm"
    marks, pos = [], len(gap) // 2
    with raw.open("wb") as f:
        f.write(gap)
        for (k, _), p in zip(items, paths):
            pcm = decode(p)
            f.write(pcm)
            f.write(gap)
            marks.append([k, round(pos * 1000 / SR), round((pos + len(pcm) // 2) * 1000 / SR)])
            pos += (len(pcm) + len(gap)) // 2
            p.unlink()
    dest = out / f"{kind}-{voice}-{surah:03d}.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", str(raw),
                    "-c:a", "libmp3lame", "-b:a", "32k", str(dest)], check=True)
    raw.unlink()
    print(f"  {dest.name} : {len(items)} passages, {pos / SR / 60:.1f} min", flush=True)
    return marks


async def main():
    tmp = out / "tmp"
    tmp.mkdir(exist_ok=True)
    timing = {"lecons": {}, "explications": {}}
    for s in mine:
        lessons, expl = items_for(s)
        if lessons:
            timing["lecons"][str(s)] = await build("lecons", s, lessons, tmp)
        timing["explications"][str(s)] = await build("explications", s, expl, tmp)
    (out / "minutage.json").write_text(json.dumps({voice: timing}), encoding="utf-8")
    tmp.rmdir()


asyncio.run(main())
