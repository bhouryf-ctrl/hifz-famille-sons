"""Réunit les minutages des lots en un seul fichier minutage.json, et vérifie qu'il ne manque rien.

Usage : python merge_minutage.py DOSSIER_DES_LOTS SORTIE.json
"""
import json
import sys
from pathlib import Path

merged = {}
for f in sorted(Path(sys.argv[1]).rglob("minutage.json")):
    for voice, t in json.loads(f.read_text(encoding="utf-8")).items():
        v = merged.setdefault(voice, {"lecons": {}, "explications": {}})
        for kind in ("lecons", "explications"):
            v[kind].update(t[kind])
for voice, t in merged.items():
    missing = [s for s in range(1, 115) if str(s) not in t["explications"]]
    print(voice, "sourates :", len(t["explications"]), "manquantes :", missing,
          "· enseignements :", sum(len(x) for x in t["lecons"].values()),
          "· explications :", sum(len(x) for x in t["explications"].values()))
bad = [v for v, t in merged.items() if len(t["explications"]) != 114]
if not merged or bad:
    sys.exit(f"minutage incomplet ({bad or 'aucune voix'}) : rien n'est publié")
Path(sys.argv[2]).write_text(json.dumps({"version": 1, "voices": merged}, separators=(",", ":")), encoding="utf-8")
