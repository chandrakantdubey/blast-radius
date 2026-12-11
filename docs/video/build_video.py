"""Assemble the demo video: trimmed scene clips + narration + burned-in captions.

Usage (repo root): python docs/video/build_video.py
Inputs: build/video/clips/*.webm + offsets.json (record.cjs), build/video/audio/*.mp3 (make_audio.py).
Outputs: build/video/blast-radius-demo.mp4 (1920x1080, H.264/AAC) and build/video/captions.srt.
"""
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1] / "build" / "video"
LEAD = 0.35  # must match record.cjs
FADE = 0.2


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def chunks(text: str, limit: int = 78) -> list[str]:
    """Split narration into caption lines at sentence ends, then at commas when too long."""
    out: list[str] = []
    for sentence in re.split(r"(?<=[.?!])\s+", text.strip()):
        parts = [sentence]
        while any(len(p) > limit for p in parts):
            p = next(p for p in parts if len(p) > limit)
            cut = p.rfind(", ", 0, limit)
            if cut == -1:
                cut = p.rfind(" ", 0, limit)
            i = parts.index(p)
            parts[i : i + 1] = [p[: cut + 1].strip(), p[cut + 1 :].strip()]
        out += parts
    return out


def ts_srt(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"


def ts_ass(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def main() -> None:
    spec = json.loads((HERE / "scenes.json").read_text())
    audio = json.loads((BUILD / "audio" / "durations.json").read_text())
    offsets = json.loads((BUILD / "clips" / "offsets.json").read_text())
    seg_dir = BUILD / "segments"
    seg_dir.mkdir(parents=True, exist_ok=True)
    cues: list[tuple[float, float, str]] = []
    clock = 0.0
    listing = []
    for scene in spec["scenes"]:
        sid = scene["id"]
        dur = offsets[sid]["duration"]
        seg = seg_dir / f"{sid}.mp4"
        vf = f"scale=1920:1080,fps=30,format=yuv420p,fade=t=in:st=0:d={FADE},fade=t=out:st={dur - FADE:.3f}:d={FADE}"
        af = f"adelay={int(LEAD * 1000)}:all=1,apad,atrim=0:{dur:.3f},aresample=48000"
        run([
            "ffmpeg", "-y", "-ss", f"{offsets[sid]['offset']:.3f}", "-i", str(BUILD / "clips" / f"{sid}.webm"),
            "-i", str(BUILD / "audio" / f"{sid}.mp3"), "-t", f"{dur:.3f}",
            "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-af", af,
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-c:a", "aac", "-b:a", "160k", str(seg),
        ])
        lines = chunks(scene["narration"])
        total_chars = sum(len(line) for line in lines)
        t = clock + LEAD
        for line in lines:
            span = audio[sid] * len(line) / total_chars
            cues.append((t, t + span, line))
            t += span
        clock += dur
        listing.append(f"file '{seg.name}'")
    (seg_dir / "list.txt").write_text("\n".join(listing) + "\n")
    joined = BUILD / "joined.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(seg_dir / "list.txt"), "-c", "copy", str(joined)])

    srt = "\n".join(f"{i}\n{ts_srt(a)} --> {ts_srt(b)}\n{text}\n" for i, (a, b, text) in enumerate(cues, 1))
    (BUILD / "captions.srt").write_text(srt)
    ass = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Cap,Noto Sans,44,&H00FFFFFF,&H00FFFFFF,&H00000000,&H9A101B31,0,0,0,0,100,100,0,0,3,14,0,2,160,160,46,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    ass += [f"Dialogue: 0,{ts_ass(a)},{ts_ass(b)},Cap,,0,0,0,,{text}" for a, b, text in cues]
    (BUILD / "captions.ass").write_text("\n".join(ass) + "\n")
    final = BUILD / "blast-radius-demo.mp4"
    run([
        "ffmpeg", "-y", "-i", str(joined), "-vf", f"ass={BUILD / 'captions.ass'}",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", str(final),
    ])
    print(f"wrote {final} ({clock:.1f}s) and {BUILD / 'captions.srt'}")


if __name__ == "__main__":
    main()
