"""Synthesize one narration clip per scene with Amazon Polly and record each clip's duration.

Usage: python docs/video/make_audio.py   (needs AWS credentials; writes build/video/audio/*.mp3)
"""
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "build" / "video" / "audio"


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def main() -> None:
    spec = json.loads((HERE / "scenes.json").read_text())
    voice = spec["voice"]
    OUT.mkdir(parents=True, exist_ok=True)
    durations = {}
    for scene in spec["scenes"]:
        mp3 = OUT / f"{scene['id']}.mp3"
        if not mp3.exists():
            subprocess.run(
                ["aws", "polly", "synthesize-speech", "--region", voice["region"], "--engine", voice["engine"],
                 "--voice-id", voice["voice_id"], "--output-format", "mp3", "--sample-rate", "24000",
                 "--text", scene["narration"], str(mp3)],
                check=True, capture_output=True,
            )
        durations[scene["id"]] = round(duration(mp3), 3)
        print(f"{scene['id']:<14} {durations[scene['id']]:6.2f}s")
    (OUT / "durations.json").write_text(json.dumps(durations, indent=2))
    print(f"total narration {sum(durations.values()):.1f}s")


if __name__ == "__main__":
    main()
