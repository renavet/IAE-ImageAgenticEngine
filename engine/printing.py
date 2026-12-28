"""Uscita per la tipografia: misure in millimetri, abbondanza, segni di taglio, più copie (o varianti) su un
foglio A4/A3, conversione in CMYK con Ghostscript e avviso sui colori che la stampa non riesce a fare.

Il PDF resta vettoriale: testi e forme sono vettori, le foto incorporate alla loro risoluzione.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import skia

from . import render as R
from .model import Document, GradientLayer, ShapeLayer
from .vector import _color, draw_document

PT_MM = 72 / 25.4
SHEETS = {"A5": (148, 210), "A4": (210, 297), "A3": (297, 420), "SRA3": (320, 450)}
GS_CMYK = [Path("/usr/share/color/icc/ghostscript/default_cmyk.icc"),
           Path("/usr/share/ghostscript/iccprofiles/default_cmyk.icc")]


def _extend_backgrounds(doc: Document, region, bleed_px: float, resolve) -> tuple[Document, list[str], list[str]]:
    """Forme rettangolari e gradienti che toccano i bordi della pagina vengono allargati nell'abbondanza,
    così dopo il taglio non resta un filo bianco. Le foto al bordo vengono solo segnalate."""
    x, y, w, h = region
    d = doc.model_copy(deep=True)
    W, H = d.canvas.width, d.canvas.height
    stretched, warn = [], []
    tol = 1.5
    for l in d.layers:
        if l.type == "group" or not d.effective(l)[0]:
            continue
        b = R.render_layer(l, resolve, W, H)[1].box
        touch = {"l": b[0] <= x + tol, "t": b[1] <= y + tol, "r": b[2] >= x + w - tol, "b": b[3] >= y + h - tol}
        inside = b[2] > x and b[0] < x + w and b[3] > y and b[1] < y + h
        if not inside or not any(touch.values()):
            continue
        t = l.transform
        if isinstance(l, GradientLayer):
            continue  # disegnato sull'intero canvas: oltre il canvas resta il colore di fondo della pagina
        if isinstance(l, ShapeLayer) and l.shape == "rect" and abs(t.rotation) < 0.01:
            s = t.scale
            if touch["l"]:
                t.x -= bleed_px
                l.width += bleed_px / s
            if touch["t"]:
                t.y -= bleed_px
                l.height += bleed_px / s
            if touch["r"]:
                l.width += bleed_px / s
            if touch["b"]:
                l.height += bleed_px / s
            stretched.append(l.name or l.id)
        elif l.type == "image":
            warn.append(f"la foto '{l.name or l.id}' tocca il bordo: allargala di {bleed_px:.0f} px per lato "
                        "(abbondanza), altrimenti dopo il taglio può restare un filo bianco")
    return d, stretched, warn


def _page_fill(doc: Document, region) -> skia.Color:
    x, y, w, h = region
    for ab in doc.artboards:
        if ab.background and abs(ab.x - x) < 1 and abs(ab.y - y) < 1:
            return _color(ab.background)
    return _color(doc.canvas.background)


def _draw_item(c: skia.Canvas, doc: Document, region, resolve, k: float, ox: float, oy: float, bleed_pt: float):
    """Disegna una pagina (zona del documento) con l'abbondanza, in punti, con la pagina rifilata in ox,oy."""
    x, y, w, h = region
    bpx = bleed_pt / k
    c.save()
    c.translate(ox, oy)
    c.scale(k, k)
    c.translate(-x, -y)
    c.clipRect(skia.Rect.MakeXYWH(x - bpx, y - bpx, w + 2 * bpx, h + 2 * bpx))
    c.drawRect(skia.Rect.MakeXYWH(x - bpx, y - bpx, w + 2 * bpx, h + 2 * bpx), skia.Paint(Color=_page_fill(doc, region)))
    draw_document(c, doc, resolve)
    c.restore()


def _marks(c: skia.Canvas, xs: list[float], ys: list[float], x0: float, y0: float, x1: float, y1: float,
           off: float, length: float):
    """Segni di taglio: per ogni linea di taglio verticale/orizzontale, trattini fuori dall'area stampata."""
    p = skia.Paint(Color=skia.ColorBLACK, StrokeWidth=0.25, Style=skia.Paint.kStroke_Style, AntiAlias=True)
    for X in xs:
        c.drawLine(X, y0 - off - length, X, y0 - off, p)
        c.drawLine(X, y1 + off, X, y1 + off + length, p)
    for Y in ys:
        c.drawLine(x0 - off - length, Y, x0 - off, Y, p)
        c.drawLine(x1 + off, Y, x1 + off + length, Y, p)


def build_pdf(path: Path, pages: list, resolve, trim_mm: tuple[float, float], bleed_mm: float = 3,
              marks: bool = True, sheet: str | None = None, copies: int = 0, gap_mm: float | None = None,
              title: str = "") -> dict:
    """pages = [(documento, (x, y, w, h)), ...] in pixel; trim_mm = formato finito (dopo il taglio)."""
    tw, th = trim_mm[0] * PT_MM, trim_mm[1] * PT_MM
    bleed = bleed_mm * PT_MM
    mlen, moff = 5 * PT_MM, 2 * PT_MM
    stream = skia.FILEWStream(str(path))
    meta = skia.PDF.Metadata()
    meta.fTitle = title
    meta.fCreator = "Image Agentic Engine"
    pdf = skia.PDF.MakeDocument(stream, meta)
    info = {"formato_mm": [round(trim_mm[0], 1), round(trim_mm[1], 1)], "abbondanza_mm": bleed_mm}
    if not sheet:
        margin = bleed + ((moff + mlen) if marks else 0)
        for doc, region in pages:
            k = tw / region[2]
            c = pdf.beginPage(tw + 2 * margin, th + 2 * margin)
            _draw_item(c, doc, region, resolve, k, margin, margin, bleed)
            if marks:
                _marks(c, [margin, margin + tw], [margin, margin + th], margin, margin, margin + tw, margin + th,
                       bleed + moff, mlen)
            pdf.endPage()
        info.update(pagine=len(pages), pagina_mm=[round((tw + 2 * margin) / PT_MM, 1),
                                                  round((th + 2 * margin) / PT_MM, 1)])
    else:
        if sheet not in SHEETS:
            raise ValueError(f"foglio sconosciuto: {sheet}. Disponibili: {list(SHEETS)}")
        gap = (gap_mm if gap_mm is not None else 2 * bleed_mm + 2) * PT_MM
        margin = 10 * PT_MM  # margine non stampabile tipico + spazio per i segni
        best = None
        for sw, sh in (SHEETS[sheet], SHEETS[sheet][::-1]):
            SW, SH = sw * PT_MM, sh * PT_MM
            nx = int((SW - 2 * margin + gap) // (tw + gap))
            ny = int((SH - 2 * margin + gap) // (th + gap))
            if nx * ny and (best is None or nx * ny > best[0]):
                best = (nx * ny, nx, ny, SW, SH)
        if best is None:
            raise ValueError(f"il formato {trim_mm[0]:.0f}x{trim_mm[1]:.0f} mm non sta su un {sheet}")
        per, nx, ny, SW, SH = best
        items = list(pages)
        if len(items) == 1:
            items = items * (copies or per)
        elif copies:
            items = [p for p in items for _ in range(copies)]
        blockw, blockh = nx * tw + (nx - 1) * gap, ny * th + (ny - 1) * gap
        bx, by = (SW - blockw) / 2, (SH - blockh) / 2
        nsheets = 0
        for s0 in range(0, len(items), per):
            c = pdf.beginPage(SW, SH)
            chunk = items[s0:s0 + per]
            xs, ys = set(), set()
            for i, (doc, region) in enumerate(chunk):
                cx, cy = i % nx, i // nx
                ox, oy = bx + cx * (tw + gap), by + cy * (th + gap)
                _draw_item(c, doc, region, resolve, tw / region[2], ox, oy, min(bleed, gap / 2))
                xs |= {ox, ox + tw}
                ys |= {oy, oy + th}
            if marks:
                _marks(c, sorted(xs), sorted(ys), bx, by, bx + blockw, by + blockh, min(bleed, gap / 2) + moff,
                       min(mlen, margin - moff - bleed))
            pdf.endPage()
            nsheets += 1
        info.update(foglio=sheet, fogli=nsheets, per_foglio=per, griglia=[nx, ny], pezzi=len(items))
    pdf.close()
    stream.flush()
    del stream
    return info


def to_cmyk(src: Path, dst: Path) -> str | None:
    """PDF RGB -> PDF CMYK con Ghostscript. Restituisce un messaggio d'errore o None."""
    gs = shutil.which("gs")
    if not gs:
        return "Ghostscript non trovato: il PDF resta in RGB (sudo apt install ghostscript)"
    cmd = [gs, "-q", "-dBATCH", "-dNOPAUSE", "-dSAFER", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.6",
           "-sColorConversionStrategy=CMYK", "-sProcessColorModel=DeviceCMYK", "-dAutoRotatePages=/None",
           f"-sOutputFile={dst}", str(src)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not dst.exists():
        return f"conversione CMYK non riuscita: {r.stderr.strip()[:300]}"
    return None


def gamut_report(rgb: np.ndarray, threshold: float = 10.0) -> dict | None:
    """Quanta parte dell'immagine cambia visibilmente passando in CMYK (andata e ritorno con il profilo di
    Ghostscript): colori troppo saturi (blu elettrico, verde acido, arancio fluo) che la stampa non fa."""
    from PIL import Image, ImageCms
    prof = next((p for p in GS_CMYK if p.exists()), None)
    if prof is None:
        return None
    import cv2
    im = Image.fromarray(rgb)
    srgb = ImageCms.createProfile("sRGB")
    cmyk = ImageCms.getOpenProfile(str(prof))
    fwd = ImageCms.buildTransform(srgb, cmyk, "RGB", "CMYK", renderingIntent=1)
    back = ImageCms.buildTransform(cmyk, srgb, "CMYK", "RGB", renderingIntent=1)
    rt = np.array(ImageCms.applyTransform(ImageCms.applyTransform(im, fwd), back))
    la = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    lb = cv2.cvtColor(rt, cv2.COLOR_RGB2LAB).astype(np.float32)
    la[..., 0] *= 100 / 255
    lb[..., 0] *= 100 / 255
    de = np.linalg.norm(la - lb, axis=-1)
    chroma = np.hypot(la[..., 1] - 128, la[..., 2] - 128)
    # contano i colori saturi: neri e grigi scuri cambiano un po' col nero di stampa, ma non è un problema
    bad = (de > threshold) & (chroma > 18)
    out = {"fuori_gamma_percento": round(float(bad.mean() * 100), 2), "delta_e_medio": round(float(de.mean()), 2)}
    if bad.mean() > 0.002:
        cols = rgb[bad].reshape(-1, 3)
        q = (cols // 32) * 32 + 16
        vals, counts = np.unique(q, axis=0, return_counts=True)
        top = vals[np.argsort(-counts)[:3]]
        out["colori_critici"] = ["#%02X%02X%02X" % tuple(int(v) for v in c) for c in top]
    return out


def export_print(project, path: Path, pages: list, trim_mm, bleed_mm=3.0, marks=True, cmyk=True,
                 sheet=None, copies=0, extend_backgrounds=True, gap_mm=None) -> dict:
    warns, stretched = [], []
    ready = []
    for doc, region in pages:
        k_px_per_mm = region[2] / trim_mm[0]
        if abs(region[3] / trim_mm[1] - k_px_per_mm) / k_px_per_mm > 0.01:
            raise ValueError(f"proporzioni diverse: la pagina è {region[2]:.0f}x{region[3]:.0f} px, il formato "
                             f"{trim_mm[0]}x{trim_mm[1]} mm")
        if extend_backgrounds and bleed_mm > 0:
            doc, st, w = _extend_backgrounds(doc, region, bleed_mm * k_px_per_mm, project.resolve)
            stretched += st
            warns += w
        ready.append((doc, region))
    dpi = region[2] / (trim_mm[0] / 25.4)
    if dpi < 250:
        warns.append(f"risoluzione {dpi:.0f} dpi: le foto possono sembrare morbide in stampa (meglio ≥ 300)")
    tmp = Path(tempfile.mkdtemp()) / "rgb.pdf"
    info = build_pdf(tmp, ready, project.resolve, trim_mm, bleed_mm, marks, sheet, copies, gap_mm,
                     title=project.path.stem)
    if cmyk:
        err = to_cmyk(tmp, Path(path))
        if err:
            warns.append(err)
            shutil.copy(tmp, path)
            info["colore"] = "RGB"
        else:
            info["colore"] = "CMYK"
        doc0, reg0 = ready[0]
        img = R.render(doc0, project.resolve).image
        x, y, w, h = [int(round(v)) for v in reg0]
        crop = (np.clip(img[max(0, y):y + h, max(0, x):x + w, :3], 0, 1) * 255).astype(np.uint8)
        if crop.size:
            step = max(1, int(max(crop.shape[:2]) / 600))
            g = gamut_report(np.ascontiguousarray(crop[::step, ::step]))
            if g:
                info["gamma_stampa"] = g
                if g["fuori_gamma_percento"] > 1:
                    warns.append(f"{g['fuori_gamma_percento']}% della pagina ha colori che in CMYK cambiano "
                                 f"visibilmente {g.get('colori_critici', '')}: controlla o scegli tinte meno sature")
    else:
        shutil.copy(tmp, path)
        info["colore"] = "RGB"
    info.update(path=str(path), bytes=Path(path).stat().st_size, dpi=round(dpi))
    if stretched:
        info["sfondi_estesi_nell_abbondanza"] = stretched
    if warns:
        info["avvisi"] = warns
    return info
