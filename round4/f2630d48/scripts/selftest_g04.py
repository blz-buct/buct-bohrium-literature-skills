"""selftest_g04.py — 两条合成用例回归。

A: case.json 提供 labels[].bbox（原位替换）→ 图中文字变成「中文（English）」
B: 只给术语表（底部对照栏）→ 不改图内区域，result.mode=legend
"""
import argparse, json, os, subprocess, sys, tempfile

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gkcore as gk

CASES = {
    "A": {
        "labels": [
            {"text": "温度 (°C)", "bbox": [40, 40, 240, 80]},
            {"text": "压力 (kPa)", "bbox": [40, 100, 240, 140]},
        ],
        "terms": [{"source": "温度", "target": "Temperature"}, {"source": "压力", "target": "Pressure"}],
    },
    "B": {"terms": [{"source": "温度", "target": "Temperature"}]},
}


def make_image(path):
    img = Image.new("RGB", (600, 400), (255, 255, 255))
    d = ImageDraw.Draw(img)
    f = gk.find_font(24)
    d.text((40, 40), "温度 (°C)", font=f, fill=(0, 0, 0))
    d.text((40, 100), "压力 (kPa)", font=f, fill=(0, 0, 0))
    d.rectangle([40, 200, 560, 380], outline=(120, 120, 120), width=2)
    img.save(path)


def run(script, *args):
    p = subprocess.run([sys.executable, script, *args], capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"{os.path.basename(script)} rc={p.returncode}\n{p.stdout}\n{p.stderr}")
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=os.path.join(tempfile.gettempdir(), "g04-selftest"))
    args = ap.parse_args()
    ok = 0
    for name, case in CASES.items():
        base = os.path.join(args.work, name)
        inp, out = os.path.join(base, "input"), os.path.join(base, "output")
        os.makedirs(inp, exist_ok=True)
        os.makedirs(out, exist_ok=True)
        make_image(os.path.join(inp, "figure.png"))
        case = dict(case, case_id=f"G04-{name}")
        with open(os.path.join(inp, "case.json"), "w", encoding="utf-8") as f:
            json.dump(case, f, ensure_ascii=False, indent=2)
        run(os.path.join(HERE, "relabel_g04.py"), "--input-dir", inp, "--out-dir", out,
            "--work-dir", os.path.join(base, "work"))
        res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
        img = Image.open(os.path.join(out, "figure.png"))
        if name == "A":
            assert res["mode"] == "inplace" and len(res["changes"]) == 2, res
            assert res["status"] == "PASS"
        else:
            assert res["mode"] == "legend" and res["status"] == "PARTIAL", res
        assert img.width >= 600
        assert os.path.isfile(os.path.join(out, "labels_check.md"))
        print(f"[{name}] OK mode={res['mode']} status={res['status']} terms={len(res['terms'])} img={img.size}")
        ok += 1
    print(f"selftest: {ok}/{len(CASES)} passed")
    sys.exit(0 if ok == len(CASES) else 1)


if __name__ == "__main__":
    main()
