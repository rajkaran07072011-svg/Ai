"""
AI Video Agent
आइडिया -> सीन प्रॉम्प्ट (Gemini) -> वीडियो क्लिप (Veo) -> एडिट (ffmpeg) -> फाइनल MP4

उपयोग:
    export GEMINI_API_KEY="आपकी_key"
    python video_agent.py "बारिश में चाय पीता एक बूढ़ा आदमी" --scenes 3 --music music.mp3
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from google import genai
from google.genai import types

TEXT_MODEL = os.getenv("TEXT_MODEL", "gemini-3.5-flash-lite")

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])


def pick_video_model() -> str:
    """उपलब्ध Veo मॉडल खुद ढूँढता है (नाम बदल जाए तो भी चले)।"""
    if os.getenv("VIDEO_MODEL"):
        return os.environ["VIDEO_MODEL"]
    try:
        names = [m.name.replace("models/", "") for m in client.models.list()
                 if "veo" in m.name.lower()]
        fast = [n for n in names if "fast" in n]
        if fast or names:
            return (fast or names)[0]
    except Exception as e:
        print("मॉडल लिस्ट नहीं मिली, डिफ़ॉल्ट इस्तेमाल हो रहा है:", e)
    return "veo-3.0-fast-generate-001"


VIDEO_MODEL = pick_video_model()
print("Veo मॉडल:", VIDEO_MODEL)


def write_scene_prompts(idea: str, n: int) -> list[str]:
    """Gemini से n सीन के अंग्रेज़ी वीडियो प्रॉम्प्ट बनवाता है।"""
    ask = (
        f"Video idea: {idea}\n"
        f"Write exactly {n} cinematic scene prompts for an AI video generator, "
        "each about 8 seconds, visually consistent with each other. "
        "Describe subject, camera movement, lighting and mood. "
        "Return ONLY a JSON array of strings."
    )
    resp = client.models.generate_content(
        model=TEXT_MODEL,
        contents=ask,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    return json.loads(resp.text)[:n]


def generate_clip(prompt: str, out: Path, aspect: str) -> Path:
    """Veo से एक क्लिप बनाकर सेव करता है।"""
    op = client.models.generate_videos(
        model=VIDEO_MODEL,
        prompt=prompt,
        config=types.GenerateVideosConfig(aspect_ratio=aspect),
    )
    while not op.done:
        print("   ... वीडियो बन रहा है")
        time.sleep(10)
        op = client.operations.get(op)
    video = op.response.generated_videos[0]
    client.files.download(file=video.video)
    video.video.save(str(out))
    return out


def run(cmd: list[str]):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg error:\n{r.stderr[-1500:]}")


def edit(clips: list[Path], final: Path, music: str | None, title: str | None):
    """क्लिप्स जोड़ता है, टाइटल और बैकग्राउंड म्यूज़िक डालता है।"""
    work = final.parent
    listfile = work / "list.txt"
    listfile.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    joined = work / "joined.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(joined)])

    current = joined
    if title:
        titled = work / "titled.mp4"
        safe = title.replace("'", "").replace(":", "")
        vf = (f"drawtext=text='{safe}':fontcolor=white:fontsize=h/18:"
              "x=(w-text_w)/2:y=h*0.1:box=1:boxcolor=black@0.5:boxborderw=12:"
              "enable='between(t,0,3)'")
        run(["ffmpeg", "-y", "-i", str(current), "-vf", vf, "-c:a", "copy", str(titled)])
        current = titled

    if music and Path(music).exists():
        run(["ffmpeg", "-y", "-i", str(current), "-stream_loop", "-1", "-i", music,
             "-filter_complex",
             "[1:a]volume=0.25[m];[0:a][m]amix=inputs=2:duration=first[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-shortest", str(final)])
    else:
        current.replace(final)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("idea", help="वीडियो का आइडिया")
    p.add_argument("--scenes", type=int, default=3)
    p.add_argument("--aspect", default="9:16", choices=["9:16", "16:9"])
    p.add_argument("--music", default=None, help="बैकग्राउंड म्यूज़िक फाइल (mp3)")
    p.add_argument("--title", default=None, help="शुरुआत में दिखने वाला टाइटल")
    p.add_argument("--out", default="output")
    a = p.parse_args()

    out = Path(a.out)
    out.mkdir(exist_ok=True)

    print("1/3 सीन प्रॉम्प्ट बन रहे हैं...")
    prompts = write_scene_prompts(a.idea, a.scenes)
    for i, s in enumerate(prompts, 1):
        print(f"   सीन {i}: {s}")

    print("2/3 क्लिप्स जनरेट हो रही हैं...")
    clips = []
    for i, s in enumerate(prompts, 1):
        print(f" सीन {i}")
        clips.append(generate_clip(s, out / f"scene_{i}.mp4", a.aspect))

    print("3/3 एडिटिंग...")
    final = out / "final_video.mp4"
    edit(clips, final, a.music, a.title)
    print(f"\nतैयार: {final}")


if __name__ == "__main__":
    main()
