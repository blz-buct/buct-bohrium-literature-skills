"""dev: failure-path tests. Each case builds a synthetic input dir, runs `pslide.py prepare`, and reports exit code / status / first exceptions."""
import json, os, shutil, subprocess, sys, time, zipfile
ROOT = "contests/cugb-p2/p2-06-paper-to-ppt"
PY = ".venv/bin/python"; S = ROOT + "/submission/scripts/pslide.py"
R = ROOT + "/dev/fixtures/real"; T = ROOT + "/dev/fixtures/templates"
def mk(name, pdf=None, tpl=None, total=9, workorder=True, case=True):
    d = f"{ROOT}/dev/cases/f-{name}"; shutil.rmtree(d, ignore_errors=True); os.makedirs(d + "/artifacts")
    if pdf: shutil.copy(pdf, d + "/paper.pdf") if isinstance(pdf, str) and os.path.exists(pdf) else open(d + "/paper.pdf", "wb").write(pdf)
    if tpl: shutil.copy(tpl, d + "/artifacts/target-template" + os.path.splitext(tpl)[1])
    if case: json.dump({"case_id": "F-" + name, "output_contract": ["case_id", "status", "editable_source", "export_artifact", "content_map", "compliance_checks", "exceptions"]}, open(d + "/case.json", "w"))
    if workorder: json.dump({"total_slides": total, "language": "en", "audience": "test"}, open(d + "/artifacts/slide-workorder.json", "w"))
    return d
def run(name, d, env=None, cmd="prepare", extra=()):
    w, o = f"{ROOT}/dev/work/f-{name}", f"{ROOT}/dev/output/f-{name}"
    shutil.rmtree(w, ignore_errors=True); shutil.rmtree(o, ignore_errors=True)
    e = dict(os.environ); e.update(env or {})
    t0 = time.time()
    r = subprocess.run([PY, "-W", "ignore", S, "--input", d, "--work", w, "--out", o, cmd, *extra], capture_output=True, text=True, env=e, timeout=600)
    res = None
    try: res = json.load(open(o + "/result.json"))
    except Exception: pass
    print("== %-14s rc=%s %4.0fs  status=%s  pptx=%s pdf=%s" % (name, r.returncode, time.time() - t0, res and res["status"], os.path.exists(o + "/presentation.pptx"), os.path.exists(o + "/presentation.pdf")))
    if res:
        ex = [x for x in res["exceptions"] if not x.startswith("[warn]") and "FONT_SUBSTITUTED" not in x and not x.startswith("[draft]")]
        for x in ex[:3]: print("     ", x[:170])
    else:
        print("      (no result.json) stderr:", r.stderr[-200:].replace("\n", " "))
    for ln in r.stdout.splitlines():
        if "!!" in ln or "FAILED" in ln or "note:" in ln: print("      >", ln[:170])
    return r
which = sys.argv[1:] or ["nopdf", "garbage", "encrypted", "notemplate", "norenderer", "nopptx", "potx", "badcount", "scanned"]
import pymupdf
if "nopdf" in which: run("nopdf", mk("nopdf"))
if "garbage" in which: run("garbage", mk("garbage", pdf=b"%PDF-1.4\nthis is not a real pdf " * 20, tpl=T + "/tplB-16x9-custom.pptx"))
if "encrypted" in which:
    src = pymupdf.open(R + "/arxiv-2103.07897v1.pdf"); enc = f"{ROOT}/dev/out/enc.pdf"
    src.save(enc, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner"); run("encrypted", mk("encrypted", pdf=enc, tpl=T + "/tplB-16x9-custom.pptx"))
if "notemplate" in which: run("notemplate", mk("notemplate", pdf=R + "/arxiv-2103.07897v1.pdf"))
if "norenderer" in which: run("norenderer", mk("norenderer", pdf=R + "/arxiv-2103.07897v1.pdf", tpl=T + "/tplB-16x9-custom.pptx"), env={"PSLIDE_SOFFICE": "none"})
if "nopptx" in which: run("nopptx", mk("nopptx", pdf=R + "/arxiv-2103.07897v1.pdf", tpl=T + "/tplB-16x9-custom.pptx"), env={"PYTHONPATH": ROOT + "/dev/fakes", "PSLIDE_NO_PIP": "1"})
if "potx" in which:
    potx = f"{ROOT}/dev/out/tpl.potx"
    with zipfile.ZipFile(T + "/tplB-16x9-custom.pptx") as zi, zipfile.ZipFile(potx, "w") as zo:
        for i in zi.infolist():
            b = zi.read(i.filename)
            if i.filename == "[Content_Types].xml": b = b.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml")
            zo.writestr(i, b)
    run("potx", mk("potx", pdf=R + "/arxiv-2103.07897v1.pdf", tpl=potx))
if "badcount" in which:
    d = mk("badcount", pdf=R + "/arxiv-2103.07897v1.pdf", tpl=T + "/tplB-16x9-custom.pptx", total=7)
    run("badcount", d)
if "scanned" in which:
    src = pymupdf.open(R + "/arxiv-2103.07897v1.pdf"); img = pymupdf.open()
    for i in range(4):
        pix = src[i].get_pixmap(dpi=110); pg = img.new_page(width=src[i].rect.width, height=src[i].rect.height); pg.insert_image(pg.rect, pixmap=pix)
    sc = f"{ROOT}/dev/out/scanned.pdf"; img.save(sc); run("scanned", mk("scanned", pdf=sc, tpl=T + "/tplB-16x9-custom.pptx"))
