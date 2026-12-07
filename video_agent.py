"""
AI Video Agent
आइडिया -> सीन प्रॉम्प्ट (Gemini) -> वीडियो क्लिप (Veo) -> एडिट (ffmpeg) -> फाइनल MP4

उपयोग:
    export GEMINI_API_KEY="आपकी_key"
    python video_agent.py "बारिश में चाय पीता एक बूढ़ा आदमी" --scenes 3 --music music.mp3
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from google import genai
from google.genai import types

TEXT_MODEL = os.getenv("TEXT_MODEL", "gemini-3.5-flash-lite")

client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"],
    http_options=types.HttpOptions(
        api_version=os.getenv("API_VERSION", "v1beta"),
        timeout=600_000,  # 10 मिनट से ज़्यादा किसी कॉल को अटकने नहीं देंगे
    ),
)


VIDEO_MODEL = os.getenv("VIDEO_MODEL", "gemini-omni-1.1-flash")
print("वीडियो मॉडल:", VIDEO_MODEL)


def write_scene_prompts(idea: str, n: int) -> list[str]:
    """Gemini से n सीन के अंग्रेज़ी वीडियो प्रॉम्प्ट बनवाता है।
    सर्वर व्यस्त हो तो दोबारा कोशिश करता है, फिर भी न चले तो सीधे आइडिया से सीन बना लेता है।"""
    ask = (
        f"Video idea: {idea}\n"
        f"Write exactly {n} cinematic scene prompts for an AI video generator, "
        "each about 8 seconds, visually consistent with each other. "
        "Describe subject, camera movement, lighting and mood. "
        "Return ONLY a JSON array of strings."
    )
    models = []
    for m in [TEXT_MODEL, "gemini-3.5-flash", "gemini-3.5-flash-lite"]:
        if m not in models:
            models.append(m)
    for model in models:
        for attempt in (1, 2, 3):
            try:
                resp = client.models.generate_content(
                    model=model,
                    contents=ask,
                    config=types.GenerateContentConfig(response_mime_type="application/json"),
                )
                prompts = json.loads(resp.text)[:n]
                if prompts:
                    return prompts
            except Exception as e:  # noqa: BLE001
                print(f"   टेक्स्ट मॉडल {model}, कोशिश {attempt}: {type(e).__name__}", flush=True)
                if "404" in str(e) or "NOT_FOUND" in str(e):
                    break  # इस नाम का मॉडल नहीं है, अगला आज़माओ
                time.sleep(10 * attempt)
    print("   Gemini टेक्स्ट अभी उपलब्ध नहीं; आइडिया से सीधे सीन बनाए जा रहे हैं।", flush=True)
    angles = ["wide establishing shot", "medium shot", "close-up detail shot",
              "tracking shot", "aerial shot", "low-angle shot"]
    return [f"Cinematic {angles[i % len(angles)]}, 9 seconds: {idea}. "
            "Consistent characters and setting, natural lighting, smooth camera movement."
            for i in range(n)]


def generate_clip(prompt: str, out: Path, aspect: str) -> Path:
    """Gemini Omni (Interactions API) से एक क्लिप बनाकर सेव करता है।"""
    last_err = None
    for attempt in (1, 2):
        try:
            t0 = time.time()
            print(f"   कोशिश {attempt}: वीडियो माँगा गया...", flush=True)
            interaction = client.interactions.create(
                model=VIDEO_MODEL,
                input=prompt,
                response_format={"type": "video", "aspect_ratio": aspect,
                                 "resolution": "720p", "delivery": "uri"},
            )
            print(f"   जवाब मिला ({int(time.time() - t0)} सेकंड)", flush=True)
            video = interaction.output_video
            uri = getattr(video, "uri", None)
            if uri:
                file_id = uri.split("/")[-1].split(":")[0]
                deadline = time.time() + 600
                while True:
                    f = client.files.get(name=f"files/{file_id}")
                    state = f.state.name
                    print("   फाइल की स्थिति:", state, flush=True)
                    if state == "ACTIVE":
                        break
                    if state == "FAILED":
                        raise RuntimeError("वीडियो जनरेशन फेल हुआ")
                    if time.time() > deadline:
                        raise TimeoutError("वीडियो 10 मिनट में तैयार नहीं हुआ")
                    time.sleep(5)
                client.files.download(file=uri, destination=str(out))
            else:
                out.write_bytes(base64.b64decode(video.data))
            return out
        except Exception as e:  # noqa: BLE001
            last_err = e
            print(f"   एरर: {type(e).__name__}: {e}", flush=True)
    raise SystemExit(f"क्लिप नहीं बन पाई: {last_err}")


def run(cmd: list[str]):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg error:\n{r.stderr[-1500:]}")


def has_audio(path: Path) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a",
                        "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return bool(r.stdout.strip())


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
        if has_audio(current):
            run(["ffmpeg", "-y", "-i", str(current), "-stream_loop", "-1", "-i", music,
                 "-filter_complex",
                 "[1:a]volume=0.25[m];[0:a][m]amix=inputs=2:duration=first[a]",
                 "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-shortest", str(final)])
        else:
            run(["ffmpeg", "-y", "-i", str(current), "-stream_loop", "-1", "-i", music,
                 "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                 "-shortest", str(final)])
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
