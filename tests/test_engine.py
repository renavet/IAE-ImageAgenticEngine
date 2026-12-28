import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from engine import render as R
from engine import vision
from engine.model import Document
from engine.ops import OpError, apply_op, export
from engine.project import Project


@pytest.fixture
def proj(tmp_path):
    p = Project.create(tmp_path / "t.iae")
    img = np.zeros((400, 600, 3), np.uint8)
    img[:, :300] = (200, 30, 30)
    img[:, 300:] = (30, 30, 200)
    Image.fromarray(img).save(tmp_path / "foto.png")
    return p, tmp_path / "foto.png"


def test_save_load_roundtrip(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    apply_op(p, "add_text", {"text": "CIAO", "effects": [{"type": "stroke", "width": 5, "color": "#000"}]})
    q = Project.open(p.path)
    assert q.doc == p.doc
    Document.model_validate_json((p.path / "doc.json").read_text())


def test_import_cover_fills_canvas(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    res = R.render(p.doc, p.resolve)
    assert res.geoms["img1"].visible_box == [0, 0, 1280, 720]
    assert (p.path / "assets" / "foto.png").exists()


def test_invalid_op_leaves_doc_unchanged(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "A"})
    before = p.doc.model_dump_json()
    rev = p.revision
    with pytest.raises(OpError):
        apply_op(p, "update_layer", {"layer_id": "text1", "patch": {"size": -5}})
    with pytest.raises(OpError):
        apply_op(p, "move_layer", {"layer_id": "nope", "dx": 3})
    with pytest.raises(OpError):
        apply_op(p, "add_text", {"text": "B", "color": "rosso"})
    assert p.doc.model_dump_json() == before
    assert p.revision == rev


def test_undo_redo(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "A", "x": 10})
    apply_op(p, "move_layer", {"layer_id": "text1", "dx": 100})
    assert p.doc.get("text1").transform.x == 110
    assert p.undo()
    assert p.doc.get("text1").transform.x == 10
    assert p.redo()
    assert p.doc.get("text1").transform.x == 110


def test_history_logged_with_author(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "A"}, author="human")
    apply_op(p, "move_layer", {"layer_id": "text1", "dx": 1}, author="agent")
    h = p.history()
    assert [e["author"] for e in h] == ["human", "agent"]
    assert h[1]["op"] == "move_layer"


def test_text_position_and_stroke_grows_box(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "TEST", "x": 100, "y": 200, "size": 100})
    vb = R.render(p.doc, p.resolve).geoms["text1"].visible_box
    assert 100 <= vb[0] < 115 and 200 <= vb[1] < 260
    apply_op(p, "add_effect", {"layer_id": "text1", "effect": {"type": "stroke", "width": 10, "color": "#000"}})
    vb2 = R.render(p.doc, p.resolve).geoms["text1"].visible_box
    assert vb2[0] <= vb[0] - 9 and vb2[2] >= vb[2] + 9


def test_arrow_points_to_target(proj):
    p, _ = proj
    apply_op(p, "add_arrow", {"x1": 200, "y1": 600, "x2": 600, "y2": 200, "effects": []})
    vb = R.render(p.doc, p.resolve).geoms["arrow1"].visible_box
    assert abs(vb[0] - 200) < 30 and abs(vb[3] - 600) < 30
    assert abs(vb[2] - 600) < 30 and abs(vb[1] - 200) < 30


def test_scale_layer_keeps_center(proj):
    p, _ = proj
    apply_op(p, "add_shape", {"shape": "rect", "x": 100, "y": 100, "width": 200, "height": 100})
    apply_op(p, "scale_layer", {"layer_id": "rect1", "factor": 2})
    b = R.render(p.doc, p.resolve).geoms["rect1"].box
    assert b == pytest.approx([0, 50, 400, 250], abs=1)


def test_align_right(proj):
    p, _ = proj
    apply_op(p, "add_shape", {"shape": "rect", "x": 100, "y": 100, "width": 200, "height": 100})
    apply_op(p, "align_layer", {"layer_id": "rect1", "horizontal": "right", "vertical": "bottom", "margin": 40})
    vb = R.render(p.doc, p.resolve).geoms["rect1"].visible_box
    assert abs(vb[2] - 1240) <= 1 and abs(vb[3] - 680) <= 1


def test_blend_multiply_darkens(proj):
    p, foto = proj
    apply_op(p, "set_canvas", {"background": "#808080"})
    apply_op(p, "add_shape", {"shape": "rect", "x": 0, "y": 0, "width": 100, "height": 100, "fill": "#808080"})
    apply_op(p, "update_layer", {"layer_id": "rect1", "patch": {"blend": "multiply"}})
    im = R.render(p.doc, p.resolve).to_pil()
    assert im.getpixel((50, 50))[0] < im.getpixel((500, 500))[0]


def test_inspect_warnings(proj):
    p, _ = proj
    apply_op(p, "set_canvas", {"background": "#FFFFFF"})
    apply_op(p, "add_text", {"text": "piccolo", "size": 30, "color": "#EEEEEE"})
    apply_op(p, "add_text", {"text": "TAGLIATO", "x": 1100, "y": 300, "size": 150, "color": "#000000"})
    w = {(x["layer"], x["type"]) for x in vision.inspect(p)["warnings"]}
    assert ("text1", "text_small") in w
    assert ("text1", "low_contrast") in w
    assert ("text2", "text_cut") in w
    assert not any(l == "text2" and t == "low_contrast" for l, t in w)


def test_free_regions(proj):
    p, _ = proj
    apply_op(p, "add_shape", {"shape": "rect", "x": 0, "y": 0, "width": 1280, "height": 240})
    regions = {r["region"] for r in vision.inspect(p)["free_regions"]}
    assert "alto-sinistra" not in regions and "basso-destra" in regions


def test_export_jpg_under_limit(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    r = export(p, "export/out.jpg")
    assert r["bytes"] < 2_000_000
    assert Image.open(r["path"]).size == (1280, 720)


def test_mask_applies_alpha(proj):
    p, foto = proj
    m = np.zeros((400, 600), np.uint8)
    m[:, :300] = 255
    Image.fromarray(m).save(p.path / "assets" / "m.png")
    apply_op(p, "import_image", {"path": str(foto), "fit": "none", "x": 0, "y": 0})
    apply_op(p, "update_layer", {"layer_id": "img1", "patch": {"mask": "assets/m.png"}})
    vb = R.render(p.doc, p.resolve).geoms["img1"].visible_box
    assert vb[2] == 300


def test_mask_edit_erase_and_restore(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto), "fit": "none", "x": 0, "y": 0})
    apply_op(p, "mask_edit", {"layer_id": "img1", "polygon": [[400, 0], [600, 0], [600, 400], [400, 400]], "feather": 0})
    vb = R.render(p.doc, p.resolve).geoms["img1"].visible_box
    assert vb[2] <= 402
    apply_op(p, "mask_edit", {"layer_id": "img1", "mode": "restore", "feather": 0,
                              "polygon": [[500, 0], [600, 0], [600, 400], [500, 400]]})
    vb = R.render(p.doc, p.resolve).geoms["img1"].visible_box
    assert vb[2] == 600
    p.undo()
    assert R.render(p.doc, p.resolve).geoms["img1"].visible_box[2] <= 402


# ---------------------------------------------------------------- v0.2: tipografia, gradienti, critica, formati

def _color_at(p, x, y):
    return R.render(p.doc, p.resolve).to_pil().getpixel((x, y))


def test_highlight_colors_word(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "AAA BBB", "x": 0, "y": 0, "size": 100, "color": "#FFFFFF",
                             "highlights": [{"match": "bbb", "color": "#FF0000"}]})
    t = R.text_content(p.doc.get("text1"), p.resolve)
    reds = (t[..., 0] > 200) & (t[..., 1] < 60) & (t[..., 3] > 200)
    whites = (t[..., 0] > 200) & (t[..., 1] > 200) & (t[..., 3] > 200)
    xs_r, xs_w = np.nonzero(reds)[1], np.nonzero(whites)[1]
    assert len(xs_r) and len(xs_w) and xs_r.min() > xs_w.max()  # la parola rossa sta a destra


def test_box_and_marker_and_spacing(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "AB", "size": 80, "style": "etichetta"})
    l = p.doc.get("text1")
    assert l.box is not None and l.uppercase
    t = R.text_content(l, p.resolve)
    assert t[t.shape[0] // 2, 6, 3] > 200  # il riquadro riempie anche i bordi
    w0 = R.text_content(l.model_copy(update={"letter_spacing": 0, "box": None}), p.resolve).shape[1]
    w1 = R.text_content(l.model_copy(update={"letter_spacing": 0.5, "box": None}), p.resolve).shape[1]
    assert w1 > w0 + 30


def test_styles_scale_with_size(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "A", "size": 100, "style": "impatto"})
    apply_op(p, "add_text", {"text": "A", "size": 200, "style": "impatto"})
    s1 = next(e for e in p.doc.get("text1").effects if e.type == "stroke").width
    s2 = next(e for e in p.doc.get("text2").effects if e.type == "stroke").width
    assert s2 == pytest.approx(2 * s1, abs=1)
    with pytest.raises(OpError):
        apply_op(p, "apply_text_style", {"layer_id": "text1", "style": "inesistente"})


def test_explicit_params_beat_style(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "A", "style": "impatto", "color": "#00FF00"})
    assert p.doc.get("text1").color == "#00FF00"


def test_gradient_layer_vignette(proj):
    p, _ = proj
    apply_op(p, "set_canvas", {"background": "#FFFFFF"})
    apply_op(p, "add_gradient", {"kind": "radial", "stops": [[0.5, "#00000000"], [1, "#000000FF"]]})
    assert _color_at(p, 640, 360)[0] > 250
    assert _color_at(p, 2, 2)[0] < 30


def test_text_gradient_and_skew(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "IIII", "size": 120, "skew": 15,
                             "gradient": {"stops": [[0, "#FF0000"], [1, "#0000FF"]], "angle": 90}})
    t = R.text_content(p.doc.get("text1"), p.resolve)
    ys, xs = np.nonzero(t[..., 3] > 250)
    top, bot = t[ys.min() + 3, xs[ys == ys.min()][0]], t[ys.max() - 3, xs[ys == ys.max()][0]]
    assert top[0] > top[2] and bot[2] > bot[0]  # rosso in alto, blu in basso
    assert xs[ys == ys.min()].mean() > xs[ys == ys.max()].mean()  # inclinato a destra


def test_adjust_temperature_vibrance(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    before = _color_at(p, 900, 360)
    apply_op(p, "adjust_layer", {"layer_id": "img1", "temperature": 60})
    after = _color_at(p, 900, 360)
    assert after[2] < before[2]  # più caldo = meno blu


def test_layer_cache_invalidates(proj):
    p, _ = proj
    apply_op(p, "add_shape", {"shape": "rect", "x": 0, "y": 0, "width": 100, "height": 100, "fill": "#FF0000"})
    assert _color_at(p, 50, 50)[0] > 250
    apply_op(p, "update_layer", {"layer_id": "rect1", "patch": {"fill": "#00FF00"}})
    assert _color_at(p, 50, 50)[1] > 250


def test_critique_flags_and_scores(proj):
    from engine import design
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    apply_op(p, "add_text", {"text": "uno due tre quattro cinque sei sette otto", "x": 1000, "y": 640, "size": 40})
    c = design.critique(p)
    codes = {i["code"] for i in c["issues"]}
    assert {"too_many_words", "text_small"} <= codes
    assert "ui_zone" in codes or "text_cut" in codes
    assert c["score"] < 70
    assert design.thumbnail_sheet(p)[:4] == b"\x89PNG"


def test_reframe_square(proj):
    from engine import design
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    apply_op(p, "add_text", {"text": "TITOLO LUNGO DI PROVA", "x": 40, "y": 40, "size": 120, "style": "impatto"})
    p2 = design.reframe(p, "1:1")
    assert (p2.doc.canvas.width, p2.doc.canvas.height) == (1080, 1080)
    res = R.render(p2.doc, p2.resolve)
    assert res.geoms["img1"].visible_box == [0, 0, 1080, 1080]
    vb = res.geoms["text1"].visible_box
    assert vb[0] > 0 and vb[2] < 1080 and abs((vb[0] + vb[2]) / 2 - 540) < 4


# ---------------------------------------------------------------- v0.3: profili e vettoriale

def test_profile_sets_canvas_and_zones(tmp_path):
    from engine import design
    p = Project.create(tmp_path / "s.iae", profile="instagram_story")
    assert (p.doc.canvas.width, p.doc.canvas.height) == (1080, 1920)
    apply_op(p, "set_canvas", {"background": "#334455"})
    apply_op(p, "add_text", {"text": "SOTTO LA BARRA", "x": 100, "y": 20, "size": 90, "style": "impatto"})
    c = design.critique(p)
    assert c["profile"] == "instagram_story"
    assert any(i["code"] == "ui_zone" for i in c["issues"])
    apply_op(p, "move_layer", {"layer_id": "text1", "y": 700})
    assert not any(i["code"] == "ui_zone" for i in design.critique(p)["issues"])
    assert design.preview_sheet(p)[:4] == b"\x89PNG"
    with pytest.raises(OpError):
        apply_op(p, "set_canvas", {"profile": "inesistente"})


def test_vector_matches_raster(proj):
    from engine import vector
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    apply_op(p, "add_gradient", {"kind": "radial", "stops": [[0.5, "#00000000"], [1, "#000000CC"]]})
    apply_op(p, "add_text", {"text": "VETTORE 5 EURO", "x": 60, "y": 60, "size": 120, "style": "giallo",
                             "highlights": [{"match": "5 EURO"}]})
    apply_op(p, "add_text", {"text": "badge", "x": 60, "y": 400, "size": 60, "style": "etichetta", "skew": 8})
    apply_op(p, "add_shape", {"shape": "arrow", "x": 700, "y": 400, "width": 300, "height": 100})
    a = np.asarray(R.render(p.doc, p.resolve).to_pil()).astype(np.float32)
    b = vector.render_skia(p.doc, p.resolve)[..., :3].astype(np.float32)
    diff = np.abs(a - b).mean(-1)
    assert diff.mean() < 4 and np.percentile(diff, 99) < 70


def test_export_pdf_svg_have_real_text(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    apply_op(p, "add_text", {"text": "TESTO VERO", "size": 100, "style": "impatto"})
    r = export(p, "export/x.pdf")
    data = Path(r["path"]).read_bytes()
    assert data[:4] == b"%PDF" and b"FontFile" in data
    assert r["layers"] == {"img1": "raster", "text1": "vettoriale"}
    r = export(p, "export/x.svg")
    svg = Path(r["path"]).read_text()
    assert svg.startswith("<?xml") and "<path" in svg


def test_align_one_axis_keeps_other(proj):
    p, _ = proj
    apply_op(p, "add_text", {"text": "BORDO", "x": -50, "y": 300, "size": 100})
    y0 = p.doc.get("text1").transform.y
    apply_op(p, "align_layer", {"layer_id": "text1", "horizontal": "center"})
    assert p.doc.get("text1").transform.y == y0


# ---------------------------------------------------------------- v0.4: tracciati e ritagli

def test_svg_path_parser_and_layer(proj):
    from engine.paths import parse_svg_path
    b = parse_svg_path("M10 10 h80 v40 h-80 z").computeTightBounds()
    assert (b.left(), b.top(), b.right(), b.bottom()) == (10, 10, 90, 50)
    a = parse_svg_path("M0 50 A 50 50 0 1 0 100 50 A 50 50 0 1 0 0 50 Z").computeTightBounds()
    assert abs(a.width() - 100) < 1 and abs(a.height() - 100) < 1
    p, _ = proj
    apply_op(p, "add_path", {"d": "M0 0 L200 0 L100 150 Z", "x": 100, "y": 100, "fill": "#00FF00"})
    vb = R.render(p.doc, p.resolve).geoms["path1"].visible_box
    assert abs(vb[0] - 100) <= 2 and abs(vb[2] - 300) <= 2 and abs(vb[3] - 250) <= 3
    with pytest.raises(OpError):
        apply_op(p, "add_path", {"d": "L 10"})


def test_clipping_mask_raster_and_vector(proj):
    from engine import vector
    p, _ = proj
    apply_op(p, "add_path", {"d": "M0 0 H400 V300 H0 Z", "x": 100, "y": 100, "fill": "#0000FF", "name": "sagoma"})
    apply_op(p, "add_path", {"d": "M0 0 H1280 V40 H0 Z M0 80 H1280 V120 H0 Z M0 160 H1280 V200 H0 Z",
                             "x": 0, "y": 100, "fill": "#FFFF00", "clip_to": "path1"})
    res = R.render(p.doc, p.resolve)
    assert res.geoms["path2"].visible_box[0] >= 99 and res.geoms["path2"].visible_box[2] <= 501
    a = np.asarray(res.to_pil()).astype(np.float32)
    b = vector.render_skia(p.doc, p.resolve)[..., :3].astype(np.float32)
    assert np.abs(a - b).mean() < 2
    assert tuple(a[110, 150]) == (255, 255, 0) and tuple(a[110, 600]) == (0, 0, 0)
    with pytest.raises(OpError):
        apply_op(p, "add_path", {"d": "M0 0 H10 V10 Z", "clip_to": "nope"})


# ---------------------------------------------------------------- v0.5: selezione colore, deformazione, canali

def test_select_color_fills_holes(proj):
    p, foto = proj  # metà sinistra rossa, destra blu
    apply_op(p, "import_image", {"path": str(foto), "fit": "none", "x": 0, "y": 0})
    r = apply_op(p, "select_color", {"layer_id": "img1", "color": "#1E1EC8", "feather": 0})
    assert 0.45 < r["selected"] < 0.55
    vb = R.render(p.doc, p.resolve).geoms["img1"].visible_box
    assert vb[0] >= 298 and vb[2] == 600


def test_warp_onto_moves_points(proj):
    p, _ = proj
    src = np.zeros((200, 200, 3), np.uint8)
    src[90:110, 90:110] = 255  # quadratino bianco al centro
    Image.fromarray(src).save(p.path / "assets" / "s.png")
    dst = np.zeros((300, 300, 3), np.uint8)
    Image.fromarray(dst).save(p.path / "assets" / "d.png")
    apply_op(p, "import_image", {"path": "assets/d.png", "fit": "none", "x": 0, "y": 0})
    apply_op(p, "import_image", {"path": "assets/s.png", "fit": "none", "x": 0, "y": 0})
    sp = [(0, 0), (200, 0), (0, 200), (200, 200), (100, 100)]
    dp = [(50, 50), (250, 50), (50, 250), (250, 250), (200, 200)]  # il centro si sposta in basso a destra
    r = apply_op(p, "warp_onto", {"source_layer_id": "img2", "target_layer_id": "img1",
                                  "src_points": sp, "dst_points": dp})
    out = np.asarray(Image.open(p.path / r["src"]))
    ys, xs = np.nonzero(out[..., 0] > 128)
    assert abs(xs.mean() - 200) < 8 and abs(ys.mean() - 200) < 8


def test_extract_channel_value(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    r = apply_op(p, "extract_channel", {"layer_id": "img1", "channel": "value"})
    assert 0.7 < r["mean"] < 0.85  # max(R,G,B) = 200 su entrambe le metà


def test_texture_deterministic_and_neutral(proj):
    p, _ = proj
    apply_op(p, "set_canvas", {"background": "#808080"})
    a = apply_op(p, "add_texture", {"kind": "canvas", "seed": 3})
    img = np.asarray(Image.open(p.path / p.doc.get(a["layer_id"]).src).convert("L")).astype(np.float32)
    assert abs(img.mean() - 128) < 3 and img.std() > 20
    out = np.asarray(R.render(p.doc, p.resolve).to_pil().convert("L")).astype(np.float32)
    assert abs(out.mean() - 128) < 6  # overlay su grigio medio: resta neutra in media


def test_blur_not_clipped_at_sprite_edge(proj):
    p, _ = proj
    apply_op(p, "set_canvas", {"background": "#000000"})
    apply_op(p, "add_path", {"d": "M 0 0 H 100 V 100 H 0 Z", "x": 300, "y": 300, "fill": "#FFFFFF"})
    apply_op(p, "adjust_layer", {"layer_id": "path1", "blur": 30})
    a = np.asarray(R.render(p.doc, p.resolve).to_pil().convert("L")).astype(np.float32)
    assert a[350, 290] > 20   # la sfocatura esce dal quadrato
    assert a[350, 350] > 150  # centro ancora pieno, posizione invariata
    row = a[350, 250:451]
    assert abs((row * np.arange(201)).sum() / row.sum() - 100) < 2  # baricentro al centro del quadrato


def test_oil_paint_keeps_colors_and_is_deterministic(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    a = apply_op(p, "oil_paint", {"brush": 6, "seed": 1})
    img = np.asarray(Image.open(p.path / p.doc.get(a["layer_id"]).src)).astype(np.float32)
    assert img[360, 200, 0] > img[360, 200, 2] and img[360, 1100, 2] > img[360, 1100, 0]  # rosso a sx, blu a dx
    b = apply_op(p, "oil_paint", {"brush": 6, "seed": 1, "below_layer": a["layer_id"]})  # stesso input
    img2 = np.asarray(Image.open(p.path / p.doc.get(b["layer_id"]).src)).astype(np.float32)
    assert np.abs(img - img2).mean() < 0.5


# ---------------------------------------------------------------- v0.7: posa e cambio d'abito

def _tshirt_mask():
    import cv2
    m = np.zeros((560, 560), np.uint8)
    pts = [(225, 60), (330, 60), (430, 100), (470, 240), (410, 265), (390, 230), (392, 500), (163, 500),
           (165, 230), (145, 265), (85, 240), (125, 100)]
    cv2.fillPoly(m, [np.array(pts, np.int32)], 255)
    return m


def test_garment_landmarks_on_tshirt_shape():
    from engine import garment as G
    gl = G.garment_landmarks(_tshirt_mask())
    assert gl["cuff_out_l"][0] < 100 and gl["cuff_out_r"][0] > 455     # punte delle maniche ai lati
    assert 150 < gl["armpit_l"][0] < 185 and 370 < gl["armpit_r"][0] < 405
    assert gl["armpit_l"][1] < gl["cuff_in_l"][1] + 5                  # l'ascella non sta sotto il polsino
    assert gl["hem_l"][1] == gl["hem_r"][1] == 500
    assert gl["neck_l"][0] < 277 < gl["neck_r"][0]


def test_detect_pose_on_sample_photo():
    skd = pytest.importorskip("skimage.data")
    from engine import vision
    path = Path(skd.__file__).parent / "astronaut.png"
    poses = vision.detect_poses(path)
    assert poses and poses[0]["confidence"] > 0.5
    kp = poses[0]["keypoints"]
    assert kp["spalla_dx"][0] < kp["naso"][0] < kp["spalla_sx"][0]   # persona di fronte
    assert kp["naso"][1] < kp["spalla_sx"][1] < kp["anca_sx"][1]


def test_garment_landmarks_sides_are_consistent():
    """Maglietta sintetica: i punti di ogni manica stanno dalla sua parte (bug: sleeve_top_l finiva a destra)."""
    import cv2
    import numpy as np
    from engine import garment as G
    m = np.zeros((400, 400), np.uint8)
    cv2.fillPoly(m, [np.int32([(150, 60), (250, 60), (330, 80), (380, 170), (330, 190), (300, 150), (300, 370),
                               (100, 370), (100, 150), (70, 190), (20, 170), (70, 80)])], 255)
    gl = G.garment_landmarks(m)
    for k in ("sleeve_top", "shoulder", "cuff_out", "cuff_in", "top_{}_0", "top_{}_1"):
        kl, kr = (k.format("l"), k.format("r")) if "{}" in k else (f"{k}_l", f"{k}_r")
        assert gl[kl][0] < 200 < gl[kr][0], k


def test_retouch_only_thin_leftovers():
    import numpy as np
    from engine import garment as G
    rgb = np.full((100, 100, 3), 120, np.uint8)
    old = np.zeros((100, 100), np.uint8); old[20:80, 20:80] = 255
    covered = old.copy(); covered[20:50, 20:23] = 0  # striscia sottile scoperta
    img, n = G.retouch_leftovers(rgb, old, covered)
    assert img is not None and 0 < n <= 4 * 60
    covered2 = old.copy(); covered2[20:80, 20:60] = 0  # zona larga: non si inventa
    img2, n2 = G.retouch_leftovers(rgb, old, covered2)
    assert img2 is None or (img2[..., 3][30:70, 30:50] == 0).all()


# ---------------------------------------------------------------- testo curvo, mockup, generativo

def test_text_on_path_and_edit(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op, OpError
    from engine import render as R
    p = Project.create(tmp_path / "t.iae", width=600, height=600, background="#000000")
    lid = apply_op(p, "add_text_on_path", {"text": "CIAO MONDO", "circle": {"cx": 300, "cy": 300, "r": 200, "side": "top"},
                                           "size": 50, "color": "#FFFFFF"})["layer_id"]
    img = np.array(R.render(p.doc, p.resolve).to_pil())
    assert img[:300].mean() > img[300:].mean() + 1  # il testo sta sopra il centro
    apply_op(p, "edit_text_on_path", {"layer_id": lid, "changes": {"circle": {"cx": 300, "cy": 300, "r": 200, "side": "bottom"}}})
    img = np.array(R.render(p.doc, p.resolve).to_pil())
    assert img[300:].mean() > img[:300].mean() + 1
    with pytest.raises(OpError):  # testo più lungo della curva
        apply_op(p, "add_text_on_path", {"text": "X" * 200, "circle": {"cx": 300, "cy": 300, "r": 50}, "size": 60})


def test_mockups_and_cylinder_print(tmp_path):
    from PIL import Image
    from engine.project import Project
    from engine.ops import apply_op
    from engine import render as R
    p = Project.create(tmp_path / "m.iae", width=900, height=600, background="#FFFFFF")
    Image.new("RGBA", (200, 100), (255, 0, 0, 255)).save(tmp_path / "logo.png")
    for kind in ("tshirt", "hoodie", "mug", "tote", "cap", "poster", "bottle"):
        r = apply_op(p, "add_mockup", {"kind": kind, "x": 50, "y": 50, "width": 300, "color": "#222222"})
        assert r["base_id"] and len(r["print_area"]) == 4
    r = apply_op(p, "add_mockup", {"kind": "mug", "x": 500, "y": 100, "width": 300, "color": "#EEEEEE"})
    logo = apply_op(p, "import_image", {"path": str(tmp_path / "logo.png"), "fit": "none"})["layer_id"]
    pr = apply_op(p, "place_on_mockup", {"layer_id": logo, "mockup_id": r["base_id"]})
    assert not p.doc.get(logo).visible and p.doc.get(pr["layer_id"]).clip_to == r["base_id"]
    img = np.array(R.render(p.doc, p.resolve).to_pil()).astype(int)
    x, y, w, h = pr["box"]
    row = img[int(y + h / 2), int(x):int(x + w)]
    red = row[:, 0] - row[:, 1]
    assert red[len(red) // 2] > red[3] + 20  # sul cilindro i bordi della stampa sono più scuri del centro


def test_generative_fill_prova_and_cloud_consent(tmp_path, monkeypatch):
    from PIL import Image
    from engine.project import Project
    from engine.ops import apply_op, OpError, export
    from engine import design
    p = Project.create(tmp_path / "g.iae", width=256, height=256, background="#3366AA")
    apply_op(p, "add_shape", {"shape": "rect", "x": 100, "y": 100, "width": 50, "height": 50, "fill": "#FF0000"})
    r = apply_op(p, "generative_fill", {"prompt": "togli il quadrato", "region": [95, 95, 60, 60], "backend": "prova"})
    L = p.doc.get(r["layer_id"])
    assert L.generated["backend"] == "prova" and L.generated["prompt"] == "togli il quadrato"
    c = design.critique(p)
    assert c["generated"] and any(i["code"] == "generated" for i in c["issues"])
    out = export(p, "export/x.png")
    assert "iae:generated" in Image.open(out["path"]).info
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    with pytest.raises(OpError, match="confirm_cloud"):
        apply_op(p, "generative_fill", {"prompt": "x", "region": [0, 0, 20, 20], "backend": "openai"})
    assert not (p.path / "generative.json").exists()


def test_generative_backends_with_fake_servers(tmp_path, monkeypatch):
    """A1111, ComfyUI e API compatibile OpenAI contro server finti: formato delle richieste e delle risposte."""
    import base64, io, json, threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from PIL import Image
    from engine import generative as GEN
    green = io.BytesIO(); Image.new("RGB", (64, 64), (0, 255, 0)).save(green, "PNG"); green = green.getvalue()
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, ctype="application/json"):
            self.send_response(200); self.send_header("Content-Type", ctype); self.end_headers(); self.wfile.write(body)

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0)); body = self.rfile.read(n); seen.append((self.path, body[:200]))
            if self.path.startswith("/sdapi/v1/"):
                self._send(json.dumps({"images": [base64.b64encode(green).decode()]}).encode())
            elif self.path == "/upload/image":
                self._send(json.dumps({"name": "up.png"}).encode())
            elif self.path == "/prompt":
                assert b"un prato" in body
                self._send(json.dumps({"prompt_id": "abc"}).encode())
            elif self.path.startswith("/v1/images/"):
                assert self.headers["Authorization"] == "Bearer sk-test"
                self._send(json.dumps({"data": [{"b64_json": base64.b64encode(green).decode()}]}).encode())

        def do_GET(self):
            if self.path.startswith("/history/abc"):
                self._send(json.dumps({"abc": {"outputs": {"10": {"images": [{"filename": "o.png", "subfolder": "", "type": "output"}]}}}}).encode())
            elif self.path.startswith("/view"):
                self._send(green, "image/png")

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    img = np.zeros((64, 64, 3), np.uint8); mask = np.zeros((64, 64), np.uint8); mask[10:30, 10:30] = 255
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    for backend, kw in (("a1111", {"url": url}), ("comfyui", {"url": url}), ("openai", {"url": url + "/v1"})):
        out, seed = GEN.run(backend, img, mask, "un prato", 7, **kw)
        assert out.shape == (64, 64, 3) and out[..., 1].mean() > 250, backend
    out, _ = GEN.run("comfyui", img, None, "un prato", 7, url=url)  # txt2img
    assert out[..., 1].mean() > 250
    srv.shutdown()
    assert any(p.startswith("/v1/images/edits") for p, _ in seen)


# ---------------------------------------------------------------- luce, rilievo, ombre, pennellate

def test_relief_follows_scene_light(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    from engine.paths import circle
    p = Project.create(tmp_path / "r.iae", width=300, height=300, background="#808080")
    c = apply_op(p, "add_path", {"d": circle(150, 150, 100), "fill": "#808080"})["layer_id"]
    means = {}
    for ang in (180, 0):  # luce da sinistra, poi da destra
        apply_op(p, "set_light", {"angle": ang, "elevation": 30})
        r = apply_op(p, "add_relief", {"layer_id": c, "mode": "dome", "size": 80, "roughness": 0, "ao": 0})["layer_id"]
        a = np.array(Image.open(p.path / p.doc.get(r).src).convert("L")).astype(float)
        means[ang] = (a[:, :60].mean(), a[:, -60:].mean())
        apply_op(p, "delete_layer", {"layer_id": r})
    assert means[180][0] > means[180][1] and means[0][1] > means[0][0]


def test_cast_shadow_goes_away_from_light(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    p = Project.create(tmp_path / "s.iae", width=400, height=300, background="#FFFFFF")
    pole = apply_op(p, "add_shape", {"shape": "rect", "x": 190, "y": 100, "width": 20, "height": 150, "fill": "#000000"})["layer_id"]
    apply_op(p, "set_light", {"angle": 180, "elevation": 30})  # da sinistra
    s = apply_op(p, "cast_shadow", {"layer_id": pole, "length": 1.0, "squash": 0.3})["layer_id"]
    L = p.doc.get(s)
    a = np.array(Image.open(p.path / L.src))[..., 3].astype(float)
    cx = L.transform.x + (a.sum(0) * np.arange(a.shape[1])).sum() / a.sum()
    assert cx > 230 and p.doc.index(s) < p.doc.index(pole)  # a destra del palo, sotto di lui


def test_paint_strokes_detail_near_focus(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    rng = np.random.default_rng(0)
    img = (rng.random((200, 400, 3)) * 255).astype(np.uint8)
    img = np.array(Image.fromarray(img).resize((400, 200), Image.NEAREST))
    Image.fromarray(np.kron(img[:25, :50], np.ones((8, 8, 1), np.uint8))).save(tmp_path / "f.png")
    p = Project.create(tmp_path / "p.iae", width=400, height=200)
    apply_op(p, "import_image", {"path": str(tmp_path / "f.png")})
    r = apply_op(p, "paint_strokes", {"brushes": [16, 4], "focus": [[60, 100, 40]], "margin": 0.2, "seed": 1})
    assert all(v > 0 for v in r["strokes"].values())
    out = np.array(Image.open(p.path / p.doc.get(r["layer_id"]).src)).astype(float)
    src = np.kron(img[:25, :50], np.ones((8, 8, 1))).astype(float)
    err_focus = np.abs(out[60:140, 20:100] - src[60:140, 20:100]).mean()
    err_margin = np.abs(out[60:140, 300:380] - src[60:140, 300:380]).mean()
    assert err_focus < err_margin  # più fedele vicino al punto focale


# ---------------------------------------------------------------- figure

def test_add_figure_poses_and_materials(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    p = Project.create(tmp_path / "f.iae", width=600, height=500, background="#556677")
    for pose, mat in (("in_piedi", "marmo"), ("indica", "dipinto"), ("seduto", "legno")):
        r = apply_op(p, "add_figure", {"x": 300, "y": 480, "height": 400, "pose": pose, "material": mat,
                                       "robe": {"color": "#EEE5D0"} if mat == "dipinto" else None})
        k = r["keypoints"]
        assert k["testa"][1] < k["bacino"][1] < k["caviglia_sx"][1]  # testa in alto, piedi in basso
        assert abs(k["caviglia_sx"][1] - 480) < 40
    ind = p.doc.layers[1].meta["figure"]["keypoints"]
    assert ind["mano_dx"][0] < ind["spalla_dx"][0] - 100  # il braccio indica verso sinistra (destra della figura)


def test_figure_from_reference_articulated(tmp_path):
    from engine import figure as F
    from engine.model import Light
    from engine.project import Project
    from engine.ops import apply_op
    rgba, kp, _ = F.render(F.POSES["in_piedi"](), 300, "bronzo", Light())
    Image.fromarray(rgba).save(tmp_path / "ref.png")
    p = Project.create(tmp_path / "r.iae", width=500, height=420, background="#808080")
    f = apply_op(p, "add_figure", {"x": 250, "y": 400, "height": 340, "pose": "indica"})
    r = apply_op(p, "figure_from_reference", {"figure_id": f["layer_id"], "reference": str(tmp_path / "ref.png"),
                                              "reference_keypoints": {k: [float(v[0]), float(v[1])] for k, v in kp.items()}})
    assert not r["parti_mancanti"] and not p.doc.get(f["layer_id"]).visible
    L = p.doc.get(r["layer_id"])
    a = np.array(Image.open(p.path / L.src))[..., 3]
    hx, hy = f["keypoints"]["mano_dx"]
    assert a[int(hy - L.transform.y) - 3:int(hy - L.transform.y) + 4, int(hx - L.transform.x) - 15:int(hx - L.transform.x) + 2].max() > 0


def test_refine_figure_is_declared(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    p = Project.create(tmp_path / "g.iae", width=300, height=300, background="#808080")
    f = apply_op(p, "add_figure", {"x": 150, "y": 290, "height": 250})["layer_id"]
    r = apply_op(p, "refine_figure", {"layer_id": f, "prompt": "statua", "backend": "prova", "strength": 0.4})
    L = p.doc.get(r["layer_id"])
    assert L.generated["kind"] == "rifinitura figura" and L.generated["based_on"] == f
    assert p.doc.index(r["layer_id"]) == p.doc.index(f) + 1


# ---------------------------------------------------------------- foto

def test_correct_verticals_straightens_converging_lines():
    import cv2
    from engine import photo
    h, w = 900, 700
    img = np.full((h, w, 3), 200, np.uint8)
    vp = (350, -1500)
    for xb in range(60, w, 45):  # verticali che convergono verso un punto sopra l'immagine
        xt = vp[0] + (xb - vp[0]) * (0 - vp[1]) / (h - vp[1])
        cv2.line(img, (xb, h - 1), (int(xt), 0), (20, 20, 20), 3)
    est = photo.vanishing_point(photo.vertical_lines(img))
    assert est is not None and est[1] < -500
    out, _ = photo.correct_verticals(img, 1.0)
    lines = photo.vertical_lines(out)
    tilts = [abs(np.degrees(np.arctan2(x2 - x1, y2 - y1))) % 180 for x1, y1, x2, y2, L in lines if L > 200]
    tilts = [min(t, 180 - t) for t in tilts]
    assert tilts and np.median(tilts) < 1.0


def test_photo_ops_create_layers(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    rng = np.random.default_rng(1)
    Image.fromarray((rng.random((120, 160, 3)) * 255).astype(np.uint8)).save(tmp_path / "f.png")
    p = Project.create(tmp_path / "p.iae", width=160, height=120)
    lid = apply_op(p, "import_image", {"path": str(tmp_path / "f.png")})["layer_id"]
    e = apply_op(p, "enhance_photo", {"layer_id": lid, "denoise": 0.3})["layer_id"]
    g = apply_op(p, "gradient_map", {"layer_id": e, "colors": ["#000080", "#FFD000"], "levels": 3})["layer_id"]
    arr = np.array(Image.open(p.path / p.doc.get(g).src))[..., :3].reshape(-1, 3)
    assert len(np.unique(arr, axis=0)) <= 3  # tre gradini, tre colori
    en = apply_op(p, "engrave", {"layer_id": e, "ink": "#000000", "paper": "#FFFFFF"})["layer_id"]
    a = np.array(Image.open(p.path / p.doc.get(en).src))[..., :3]
    assert np.all(np.abs(a[..., 0].astype(int) - a[..., 1]) < 2)  # solo inchiostro e carta (grigi)
    assert not p.doc.get(lid).visible and p.doc.get(en).visible


# ---------------------------------------------------------------- Fase 11: SVG e pennellate ottimizzate

def test_import_svg_shapes_gradients_text(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    from engine import render as R
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
      <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="red"/>
      <stop offset="1" stop-color="blue"/></linearGradient></defs>
      <rect x="0" y="0" width="100" height="50" fill="url(#g)"/>
      <g transform="translate(50,75)"><circle r="20" fill="#00FF00" opacity="0.5"/></g>
      <line x1="0" y1="99" x2="100" y2="99" stroke="black" stroke-width="2"/>
      <text x="50" y="40" text-anchor="middle" font-size="10" fill="white">CIAO</text>
      <filter id="f"/></svg>"""
    p = Project.create(tmp_path / "s.iae", width=200, height=200, background="#FFFFFF")
    r = apply_op(p, "import_svg", {"svg": svg, "width": 200})
    assert r["count"] == 4 and r["size"] == [200.0, 200.0]
    img = np.array(R.render(p.doc, p.resolve).to_pil()).astype(int)
    assert img[50, 10, 0] > 150 and img[50, 190, 2] > 150  # gradiente da rosso a blu
    assert img[150, 100, 1] > 150 and img[150, 100, 0] > 100  # cerchio verde semitrasparente sul bianco
    assert p.doc.layers[-1].type == "text"


def test_paint_refine_reduces_error(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    rng = np.random.default_rng(3)
    img = np.kron((rng.random((12, 16, 3)) * 255).astype(np.uint8), np.ones((16, 16, 1), np.uint8))
    Image.fromarray(img).save(tmp_path / "f.png")
    p = Project.create(tmp_path / "p.iae", width=256, height=192)
    apply_op(p, "import_image", {"path": str(tmp_path / "f.png")})
    r = apply_op(p, "paint_strokes", {"brushes": [16, 8], "refine": 3000, "seed": 1})
    e = r["errore_medio"]
    assert e["errore_dopo"] < e["errore_prima"] * 0.9 and r["strokes"]["ottimizzate"] > 0


def test_paint_relax_reduces_error(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    rng = np.random.default_rng(5)
    img = np.kron((rng.random((12, 16, 3)) * 255).astype(np.uint8), np.ones((16, 16, 1), np.uint8))
    Image.fromarray(img).save(tmp_path / "f.png")
    p = Project.create(tmp_path / "p.iae", width=256, height=192)
    apply_op(p, "import_image", {"path": str(tmp_path / "f.png")})
    r = apply_op(p, "paint_strokes", {"brushes": [16, 8], "relax": 400, "seed": 1})
    e = r["errore_medio"]
    assert r["rilassate"] > 0 and e["errore_dopo"] < e["errore_prima"]


def test_vectorize_makes_paths_and_svg(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    img = np.full((120, 160, 3), 230, np.uint8)
    cv2.circle(img, (50, 60), 30, (200, 30, 30), -1)
    cv2.rectangle(img, (95, 25), (145, 95), (20, 60, 180), -1)
    cv2.circle(img, (120, 60), 12, (230, 230, 230), -1)   # buco nel rettangolo
    Image.fromarray(img).save(tmp_path / "v.png")
    p = Project.create(tmp_path / "p.iae", width=160, height=120)
    lid = apply_op(p, "import_image", {"path": str(tmp_path / "v.png")})["layer_id"]
    r = apply_op(p, "vectorize", {"layer_id": lid, "colors": 4, "hide_original": True})
    assert len(r["layer_ids"]) >= 3 and r["errore_medio"] < 20
    out = tmp_path / "v.svg"
    export(p, str(out))
    assert out.exists() and "<path" in out.read_text()


def test_vectorize_remove_background(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    img = np.full((120, 160, 3), 250, np.uint8)
    cv2.circle(img, (80, 60), 35, (20, 40, 120), -1)
    Image.fromarray(img).save(tmp_path / "l.png")
    p = Project.create(tmp_path / "p.iae", width=160, height=120)
    lid = apply_op(p, "import_image", {"path": str(tmp_path / "l.png")})["layer_id"]
    r = apply_op(p, "vectorize", {"layer_id": lid, "colors": 3, "remove_background": True})
    fills = [p.doc.get(i).fill for i in r["layer_ids"]]
    assert fills and all(int(f[1:3], 16) < 200 for f in fills)


def test_figure_saves_depth_for_controlnet(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op, _figure_depth, _layer_alpha
    p = Project.create(tmp_path / "p.iae", width=300, height=400)
    lid = apply_op(p, "add_figure", {"x": 150, "y": 380, "height": 340, "pose": "contrapposto"})["layer_id"]
    d = _figure_depth(p, lid)
    inside = _layer_alpha(p, lid) > 0.5
    assert d.shape == (400, 300) and d[inside].mean() > 60 and d[~inside].mean() < 10
    assert d[inside].std() > 20  # c'è forma, non una sagoma piatta


def test_combine_paths_subtract_text_and_union(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op, _layer_alpha
    p = Project.create(tmp_path / "p.iae", width=400, height=300)
    c = apply_op(p, "add_shape", {"shape": "ellipse", "x": 50, "y": 50, "width": 200, "height": 200,
                                  "fill": "#112233"})["layer_id"]
    t = apply_op(p, "add_text", {"text": "AB", "x": 60, "y": 100, "size": 90, "color": "#000"})["layer_id"]
    r = apply_op(p, "combine_paths", {"layer_ids": [c, t], "mode": "subtract"})
    a = _layer_alpha(p, r["layer_id"])
    full = _layer_alpha(p, c)  # nascosto ma la sagoma resta calcolabile
    assert a.sum() < full.sum() * 0.97 and a.sum() > full.sum() * 0.5
    assert p.doc.get(r["layer_id"]).fill == "#112233" and not p.doc.get(c).visible
    s1 = apply_op(p, "add_shape", {"shape": "rect", "x": 0, "y": 0, "width": 100, "height": 100})["layer_id"]
    s2 = apply_op(p, "add_shape", {"shape": "rect", "x": 50, "y": 0, "width": 100, "height": 100})["layer_id"]
    u = apply_op(p, "combine_paths", {"layer_ids": [s1, s2], "mode": "union"})
    assert u["bbox"] == [0.0, 0.0, 150.0, 100.0]


def test_repeat_layer_modes(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op, _layer_alpha
    p = Project.create(tmp_path / "p.iae", width=400, height=300)
    d = apply_op(p, "add_shape", {"shape": "ellipse", "x": 10, "y": 10, "width": 20, "height": 20})["layer_id"]
    g = apply_op(p, "repeat_layer", {"layer_id": d, "mode": "brick", "gap": 10, "region": [0, 0, 400, 300]})
    assert g["copie"] > 100 and _layer_alpha(p, g["layer_id"]).mean() > 0.2 * (255 if _layer_alpha(p, g["layer_id"]).max() > 1 else 1)
    h = apply_op(p, "add_path", {"d": "M 0 0 L 50 0 L 50 80 Z", "x": 150, "y": 100, "fill": "#AA0000"})["layer_id"]
    m = apply_op(p, "repeat_layer", {"layer_id": h, "mode": "mirror", "at": [200, 0]})
    a = _layer_alpha(p, m["layer_id"])
    assert abs(float(a[:, :200].sum()) - float(a[:, 200:].sum())) < 0.02 * float(a.sum())  # simmetrica
    img = np.zeros((40, 40, 3), np.uint8); img[:, :20] = 200
    Image.fromarray(img).save(tmp_path / "i.png")
    i = apply_op(p, "import_image", {"path": str(tmp_path / "i.png"), "fit": "none", "x": 180, "y": 40})["layer_id"]
    r = apply_op(p, "repeat_layer", {"layer_id": i, "mode": "radial", "count": 6, "center": [200, 150]})
    assert p.doc.get(r["layer_id"]).type == "image" and r["copie"] == 6


def test_blend_modes_match_skia():
    import skia
    from engine import render as R
    from engine.vector import _BLEND
    cb = np.array([[0.2, 0.6, 0.9]], np.float32)
    cs = np.array([[0.7, 0.3, 0.5]], np.float32)
    for mode, bm in _BLEND.items():
        if mode == "normal":
            continue
        s = skia.Surface(1, 1)
        c = s.getCanvas()
        c.clear(skia.Color4f(*cb[0], 1.0))
        c.drawRect(skia.Rect.MakeWH(1, 1), skia.Paint(Color4f=skia.Color4f(*cs[0], 1.0), BlendMode=bm))
        ref = s.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)[0, 0, :3] / 255
        assert np.abs(R.blend_colors(cb, cs, mode)[0] - ref).max() < 4 / 255, mode


def test_curves_identity_and_contrast():
    from engine import render as R
    ident = R.curve_lut([[0, 0], [255, 255]])
    assert np.abs(ident - np.linspace(0, 1, 1024)).max() < 1e-3
    s = R.curve_lut([[0, 0], [64, 40], [192, 215], [255, 255]])
    assert np.all(np.diff(s) >= -1e-6) and s[256] < 0.25 and s[768] > 0.75


def test_retouch_heals_spots_and_wires(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op, export
    h, w = 240, 360
    yy, xx = np.mgrid[0:h, 0:w]
    clean = np.dstack([110 + xx * 0.2, 150 + yy * 0.15, 210 + 0 * xx]).astype(np.uint8)
    rng = np.random.default_rng(1)
    clean = np.clip(clean + rng.normal(0, 2, clean.shape), 0, 255).astype(np.uint8)
    dirty = clean.copy()
    cv2.line(dirty, (0, 60), (359, 100), (40, 40, 45), 3, cv2.LINE_AA)
    cv2.circle(dirty, (200, 180), 6, (50, 50, 50), -1)
    Image.fromarray(dirty).save(tmp_path / "d.png")
    p = Project.create(tmp_path / "p.iae", width=w, height=h)
    lid = apply_op(p, "import_image", {"path": str(tmp_path / "d.png")})["layer_id"]
    f = apply_op(p, "find_defects", {"layer_id": lid, "kind": "wires"})
    assert f["trovati"] >= 1
    s = apply_op(p, "find_defects", {"layer_id": lid, "kind": "spots", "max_size": 20})
    assert any(abs(x - 200) < 4 and abs(y - 180) < 4 for x, y, _ in s["spots"])
    apply_op(p, "retouch", {"layer_id": lid, "lines": f["lines"], "spots": s["spots"]})
    out = np.array(Image.open(export(p, str(tmp_path / "o.png"))["path"]).convert("RGB")).astype(float)
    m = np.zeros((h, w), np.uint8)
    cv2.line(m, (0, 60), (359, 100), 255, 3)
    cv2.circle(m, (200, 180), 6, 255, -1)
    before = np.abs(dirty.astype(float) - clean)[m > 0].mean()
    after = np.abs(out - clean)[m > 0].mean()
    assert after < before * 0.15


def test_dodge_burn_layer(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    Image.fromarray(np.full((100, 100, 3), 100, np.uint8)).save(tmp_path / "g.png")
    p = Project.create(tmp_path / "p.iae", width=100, height=100)
    lid = apply_op(p, "import_image", {"path": str(tmp_path / "g.png")})["layer_id"]
    r = apply_op(p, "dodge_burn", {"layer_id": lid, "areas": [{"x": 30, "y": 50, "r": 15, "amount": 60},
                                                              {"x": 70, "y": 50, "r": 15, "amount": -60}],
                                   "feather": 4})
    L = p.doc.get(r["layer_id"])
    assert L.blend == "soft_light" and L.clip_to == lid
    from engine import render as R
    res = R.render(p.doc, p.resolve).image
    v = res[..., :3].mean(-1)
    assert v[50, 30] > v[50, 50] + 0.03 and v[50, 70] < v[50, 50] - 0.03


def test_groups_move_scale_rotate_duplicate_delete(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op, _group_box
    from engine import render as R
    p = Project.create(tmp_path / "p.iae", width=600, height=400)
    a = apply_op(p, "add_shape", {"shape": "rect", "x": 100, "y": 100, "width": 50, "height": 50})["layer_id"]
    b = apply_op(p, "add_shape", {"shape": "rect", "x": 200, "y": 100, "width": 50, "height": 50})["layer_id"]
    g = apply_op(p, "group_layers", {"layer_ids": [a, b], "name": "coppia"})["layer_id"]
    assert p.doc.get(a).group == g and p.doc.index(g) > p.doc.index(b)
    apply_op(p, "move_layer", {"layer_id": g, "dx": 10, "dy": 20})
    assert p.doc.get(a).transform.x == 110 and p.doc.get(b).transform.y == 120
    apply_op(p, "move_layer", {"layer_id": g, "x": 0, "y": 0})
    assert tuple(round(v) for v in _group_box(p, g)[:2]) == (0, 0)
    apply_op(p, "scale_layer", {"layer_id": g, "factor": 2, "keep_center": False})
    x0, y0, x1, y1 = _group_box(p, g)
    assert round(x1 - x0) == 300 and round(y1 - y0) == 100
    apply_op(p, "rotate_layer", {"layer_id": g, "angle": 90})
    x0, y0, x1, y1 = _group_box(p, g)
    assert round(x1 - x0) == 100 and round(y1 - y0) == 300
    # opacità e visibilità del gruppo valgono per i membri
    apply_op(p, "update_layer", {"layer_id": g, "patch": {"opacity": 0.5}})
    img = R.render(p.doc, p.resolve).image
    assert 0.4 < img[150, 150, 0] < 0.6  # rosso pieno al 50% sul nero (rect1 dopo scala e rotazione)
    assert round(y0) == -100  # rect2 era a destra: ruotando in senso antiorario va sopra
    d = apply_op(p, "duplicate_layer", {"layer_id": g})["layer_id"]
    assert len(p.doc.members(d)) == 2 and {m.id for m in p.doc.members(d)}.isdisjoint({a, b})
    apply_op(p, "set_visibility", {"layer_id": d, "visible": False})
    assert all(not p.doc.effective(m)[0] for m in p.doc.members(d))
    apply_op(p, "delete_layer", {"layer_id": d})
    assert len(p.doc.layers) == 3
    apply_op(p, "ungroup", {"layer_id": g})
    assert p.doc.get(a).group is None and len(p.doc.layers) == 2


def test_artboards_export_and_duplicate(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op, export
    p = Project.create(tmp_path / "p.iae", width=400, height=400)
    apply_op(p, "add_shape", {"shape": "ellipse", "x": 100, "y": 100, "width": 200, "height": 200,
                              "fill": "#FF0000"})
    r = apply_op(p, "add_artboard", {"name": "storia", "width": 400, "height": 700, "background": "#0000FF"})
    assert len(p.doc.artboards) == 2 and p.doc.canvas.width >= 400 + 400 and p.doc.canvas.height == 700
    out = export(p, str(tmp_path / "x.png"), artboard="all")
    assert len(out["files"]) == 2
    s = np.array(Image.open(out["files"][1]).convert("RGB"))
    assert s.shape[:2] == (700, 400) and s[10, 10, 2] > 200  # fondo blu della tavola
    d = apply_op(p, "duplicate_artboard", {"artboard": "tavola 1", "name": "quadrato piccolo", "width": 200,
                                           "height": 200})
    assert d["livelli"] == 1 and abs(d["scala"] - 0.5) < 1e-6
    small = np.array(Image.open(export(p, str(tmp_path / "s.png"), artboard="quadrato piccolo")["path"])
                     .convert("RGB"))
    assert small.shape[:2] == (200, 200) and small[100, 100, 0] > 200 and small[5, 5, 0] < 50
    pdf = export(p, str(tmp_path / "t.pdf"), artboard="all")
    assert pdf["pages"] == 3
    svg = export(p, str(tmp_path / "t.svg"), artboard="storia")
    assert 'width="400"' in Path(svg["path"]).read_text()[:400]


def test_components_sync_and_overrides(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    p = Project.create(tmp_path / "p.iae", width=800, height=400)
    bg = apply_op(p, "add_shape", {"shape": "rect", "x": 10, "y": 10, "width": 120, "height": 40,
                                   "fill": "#222222", "name": "fondo"})["layer_id"]
    tx = apply_op(p, "add_text", {"text": "CIAO", "x": 20, "y": 15, "size": 24, "name": "etichetta"})["layer_id"]
    g = apply_op(p, "group_layers", {"layer_ids": [bg, tx]})["layer_id"]
    c = apply_op(p, "make_component", {"layer_id": g, "name": "badge"})["component_id"]
    i1 = apply_op(p, "place_component", {"component_id": c, "x": 300, "y": 100})["layer_id"]
    i2 = apply_op(p, "place_component", {"component_id": c, "x": 300, "y": 200, "scale": 2,
                                         "overrides": {"etichetta": {"text": "MONDO"}}})["layer_id"]
    texts = lambda i: [m.text for m in p.doc.members(i) if m.type == "text"]
    assert texts(i1) == ["CIAO"] and texts(i2) == ["MONDO"]
    apply_op(p, "update_layer", {"layer_id": bg, "patch": {"fill": "#AA0000"}})
    apply_op(p, "update_layer", {"layer_id": tx, "patch": {"text": "HELLO"}})
    apply_op(p, "move_layer", {"layer_id": i1, "dx": 50})
    r = apply_op(p, "sync_component", {"component_id": c})
    assert r["aggiornate"] == 2
    assert texts(i1) == ["HELLO"] and texts(i2) == ["MONDO"]  # l'override resta
    fills = [m.fill for i in (i1, i2) for m in p.doc.members(i) if m.type == "shape"]
    assert fills == ["#AA0000", "#AA0000"]
    from engine.ops import _group_box
    assert round(_group_box(p, i1)[0]) == 350 and round(_group_box(p, i2)[2] - _group_box(p, i2)[0]) == 240
    apply_op(p, "set_instance_overrides", {"layer_id": i1, "overrides": {"fondo": {"fill": "#00AA00"}}})
    assert [m.fill for m in p.doc.members(i1) if m.type == "shape"] == ["#00AA00"]


def test_make_variants_csv_fit_and_restore(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    p = Project.create(tmp_path / "p.iae", width=400, height=300)
    apply_op(p, "add_shape", {"shape": "rect", "x": 0, "y": 0, "width": 400, "height": 100, "fill": "#123456",
                              "name": "fascia"})
    apply_op(p, "add_text", {"text": "Nome", "x": 20, "y": 150, "size": 60, "max_width": 360, "name": "nome"})
    (tmp_path / "d.csv").write_text("nome;fascia.fill\nAl;#FF0000\nBartolomeo Massimiliano Esposito;#00FF00\n")
    before = p.doc.model_dump_json()
    r = apply_op(p, "make_variants", {"csv_path": str(tmp_path / "d.csv"), "out": "export/v_{n}_{nome}.png",
                                      "pdf": "export/tutte.pdf"})
    assert r["varianti"] == 2 and (p.path / "export" / "tutte.pdf").exists()
    assert 2 in r.get("avvisi", {})  # il nome lungo è stato ridotto
    assert p.doc.model_dump_json() == before  # il modello resta intatto
    a = np.array(Image.open(r["files"][0]).convert("RGB"))
    b = np.array(Image.open(r["files"][1]).convert("RGB"))
    assert a[50, 200, 0] > 200 and b[50, 200, 1] > 200
    ys = np.nonzero((b[100:, :, :].astype(int).sum(-1) > 300).any(1))[0]
    assert ys.max() + 100 < 150 + 60 * 1.6  # resta su una riga, non scende sopra il resto


@pytest.mark.skipif(not __import__("shutil").which("gs"), reason="serve Ghostscript")
def test_export_print_cmyk_bleed_marks_sheet(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    p = Project.create(tmp_path / "p.iae", width=1004, height=650)  # 85x55 mm a 300 dpi
    apply_op(p, "add_shape", {"shape": "rect", "x": 0, "y": 0, "width": 1004, "height": 650, "fill": "#E07A2E",
                              "name": "fondo"})
    r = apply_op(p, "export_print", {"path": "export/b.pdf", "width_mm": 85})
    assert r["colore"] == "CMYK" and "fondo" in r["sfondi_estesi_nell_abbondanza"]
    assert abs(r["pagina_mm"][0] - (85 + 2 * (3 + 7))) < 0.2
    data = (p.path / "export" / "b.pdf").read_bytes().decode("latin1")
    assert "DeviceCMYK" in data
    s = apply_op(p, "export_print", {"path": "export/a4.pdf", "width_mm": 85, "sheet": "A4"})
    assert s["per_foglio"] >= 8 and s["fogli"] == 1  # con 3 mm di abbondanza tra i pezzi
    assert p.doc.get("rect1").width == 1004  # l'abbondanza non tocca il documento


def test_judge_svg_scores_and_feedback(tmp_path):
    from engine.project import Project
    from engine.ops import apply_op
    ref = np.zeros((300, 400, 3), np.uint8)
    ref[:] = (70, 130, 200)
    ref[200:] = (20, 60, 110)
    cv2.circle(ref, (280, 120), 50, (240, 140, 40), -1)
    Image.fromarray(ref).save(tmp_path / "r.png")
    base = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" '
            'fill="#4682C8"/><rect y="200" width="400" height="100" fill="#143C6E"/>{}</svg>')
    good = base.format('<circle cx="280" cy="120" r="50" fill="#F08C28"/>')
    nosun = base.format("")
    p = Project.create(tmp_path / "p.iae", width=400, height=300)
    g = apply_op(p, "judge_svg", {"svg": "ecco il disegno:\n```svg\n" + good + "\n```", "reference": str(tmp_path / "r.png")})
    n = apply_op(p, "judge_svg", {"svg": nosun, "reference": str(tmp_path / "r.png")})
    assert g["punteggio"] > 97 and n["punteggio"] < g["punteggio"] - 3
    assert any("#F08C28" in c for c in n["critiche"]) and "#F08C28" in n["feedback"]
    bad = apply_op(p, "judge_svg", {"svg": "<svg><rect"})
    assert bad["valido"] is False and bad["punteggio"] == 0
    assert (p.path / "export" / "giudice.png").exists() and p.doc.layers == []
    free = apply_op(p, "judge_svg", {"svg": good})  # senza riferimento: critica di design
    assert free["valido"] and 0 <= free["punteggio"] <= 100


# ---------------------------------------------------------------- v0.20: agente più forte, GUI veloce, video

def _three_texts(p):
    apply_op(p, "add_text", {"text": "UNO", "x": 100, "y": 100, "size": 40})
    apply_op(p, "add_text", {"text": "DUE", "x": 103, "y": 200, "size": 40})   # 3 px fuori: quasi allineato
    apply_op(p, "add_shape", {"shape": "rect", "x": 700, "y": 400, "width": 200, "height": 80})


def test_batch_refs_atomic_single_undo(proj):
    from engine.ops import apply_batch
    p, _ = proj
    r = apply_batch(p, [{"op": "add_text", "params": {"text": "A"}},
                        {"op": "add_effect", "params": {"layer_id": "$0.layer_id",
                                                        "effect": {"type": "stroke", "width": 4, "color": "#000"}}}])
    lid = r["results"][0]["layer_id"]
    assert p.doc.get(lid).effects
    n, rev = len(p.doc.layers), p.revision
    with pytest.raises(OpError, match="passo 1"):
        apply_batch(p, [{"op": "add_text", "params": {"text": "B"}}, {"op": "move_layer", "params": {"layer_id": "zzz"}}])
    assert len(p.doc.layers) == n and p.revision == rev  # niente a metà
    assert p.undo() and not p.doc.layers  # un solo annulla per tutto il batch


def test_try_steps_leaves_document_untouched(proj):
    from engine.ops import try_steps, compare_sheet
    p, _ = proj
    apply_op(p, "add_text", {"text": "CIAO", "x": 50, "y": 50, "size": 60})
    before, rev = p.doc.model_dump_json(), p.revision
    res, results, doc = try_steps(p, [{"op": "set_canvas", "params": {"background": "#FF0000"}}])
    assert res.image[5, 5, 0] > 0.9 and p.doc.model_dump_json() == before and p.revision == rev
    jpg, rep = compare_sheet(p, [{"label": "rosso", "steps": [{"op": "set_canvas", "params": {"background": "#F00"}}]},
                                 {"label": "rotto", "steps": [{"op": "move_layer", "params": {"layer_id": "x"}}]}], 200)
    assert jpg[:2] == b"\xff\xd8" and rep[0]["ok"] and not rep[1]["ok"]
    assert p.doc.model_dump_json() == before


def test_eye_finds_near_misalignment_with_fix(proj):
    from engine import eye
    p, _ = proj
    _three_texts(p)
    a = eye.analyze(p)
    nm = [n for n in a["alignment"]["near_misses"] if {n["a"], n["b"]} == {"text1", "text2"} and n["edge"] == "left"]
    assert nm and nm[0]["off_px"] == pytest.approx(3, abs=0.6)
    fix = nm[0]["fix"]
    apply_op(p, fix["op"], fix["params"])
    a2 = eye.analyze(p)
    assert not [n for n in a2["alignment"]["near_misses"] if {n["a"], n["b"]} == {"text1", "text2"} and n["edge"] == "left"]
    assert any(g["axis"] == "x" for g in a2["alignment"]["guides"])
    assert a["palette"] and "center" in a["balance"]
    assert eye.look(p, 400)[:2] == b"\xff\xd8" and eye.look(p, 300, region=[50, 50, 300, 300])[:2] == b"\xff\xd8"


def test_incremental_render_matches_full(proj):
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    _three_texts(p)
    apply_op(p, "add_effect", {"layer_id": "text1", "effect": {"type": "drop_shadow", "dx": 0, "dy": 6, "blur": 8, "color": "#000000AA"}})
    p.rendered()
    for dx in (5, 7, -3):  # stesso livello più volte: riusa composizione sotto e ritaglio spostato
        apply_op(p, "move_layer", {"layer_id": "text1", "dx": dx, "dy": 2})
        fast = p.rendered()
        R._layer_cache.clear(); R._shape_index.clear()
        ref = R.render(p.doc, p.resolve)
        assert float(np.abs(fast.image - ref.image).max()) < 1e-6
        assert fast.geoms["text1"].visible_box == ref.geoms["text1"].visible_box


def test_motion_presets_frames_and_video(proj):
    import shutil as _sh
    from engine import motion
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    apply_op(p, "add_text", {"text": "CIAO MONDO", "x": 200, "y": 300, "size": 60, "color": "#FFFFFF"})
    apply_op(p, "set_timeline", {"duration": 2, "fps": 10})
    apply_op(p, "animate_preset", {"layer_id": "text1", "preset": "fade_in", "start": 0, "duration": 1})
    apply_op(p, "animate", {"layer_id": "img1", "prop": "scale", "keys": [[0, 1], [2, 1.2, "linear"]]})
    f0 = motion.frame_doc(p.doc, 0.0, p.resolve)
    f1 = motion.frame_doc(p.doc, 2.0, p.resolve)
    assert f0.get("text1").opacity == pytest.approx(0) and f1.get("text1").opacity == pytest.approx(1)
    t0, t1 = f0.get("img1").transform, f1.get("img1").transform
    assert t1.scale == pytest.approx(t0.scale * 1.2, rel=1e-3) and t1.x < t0.x  # scala attorno al centro
    assert motion.value_at(p.doc.get("text1").keyframes["opacity"], 0.5, 1) == pytest.approx(0.875, abs=0.01)
    assert motion.filmstrip(p, 4, 120)[:2] == b"\xff\xd8"
    apply_op(p, "stagger", {"layer_ids": ["text1", "img1"], "preset": "pop_in", "step": 0.2})
    assert "scale" in p.doc.get("text1").keyframes
    apply_op(p, "clear_animation", {"layer_id": "img1"})
    assert p.doc.get("img1").keyframes is None
    if motion.ffmpeg_exe():
        r = export(p, "export/v.gif")
        assert r["frames"] == 20 and Path(r["path"]).stat().st_size > 1000


# ---------------------------------------------------------------- v0.21: formato versionato, catalogo stabile

def test_every_op_is_catalogued_and_documented():
    import re
    from engine import catalog, ops
    assert set(ops.OPS) == set(catalog.CATALOG), "ogni operazione va classificata in engine/catalog.py"
    for old, new in catalog.DEPRECATED.items():
        assert new in ops.OPS and old not in ops.OPS
    for name, fn in ops.OPS.items():
        first = (fn.__doc__ or "").strip().split("\n")[0]
        assert first and re.match(r"^[A-ZÀ-Ü\"(]", first), f"{name}: la prima riga deve riassumere l'operazione"
        for p in catalog.params(fn):
            assert p["type"] != "?", f"{name}.{p['name']} senza tipo"


def test_reference_doc_is_up_to_date():
    from engine import catalog
    ref = Path(__file__).resolve().parent.parent / "docs" / "OPERAZIONI.md"
    assert ref.read_text(encoding="utf-8") == catalog.reference_markdown(), \
        "rigenera: python -m engine.catalog > docs/OPERAZIONI.md"


def test_deprecated_names_still_work_with_warning(proj):
    from engine.ops import apply_batch
    p, foto = proj
    apply_op(p, "import_image", {"path": str(foto)})
    r = apply_op(p, "adjust", {"layer_id": "img1", "brightness": 10})
    assert "adjust_layer" in r["deprecated"] and p.doc.get("img1").adjust.brightness == 10
    apply_batch(p, [{"op": "reorder", "params": {"layer_id": "img1", "position": "top"}}])
    with pytest.raises(OpError, match="move_layer"):
        apply_op(p, "move_layer2", {})


def test_old_project_is_migrated_with_backup(tmp_path):
    from engine.migrate import FormatError
    d = tmp_path / "vecchio.iae"
    (d / "assets").mkdir(parents=True)
    old = {"version": 0, "canvas": {"width": 200, "height": 100, "background": "#112233"},
           "layers": [{"id": "s1", "type": "shape", "shape": "rect", "width": 50, "height": 50,
                       "clip_to": "sparito", "group": "gruppo_tolto"}]}
    (d / "doc.json").write_text(json.dumps(old), encoding="utf-8")
    p = Project.open(d)
    assert p.doc.version == 1 and p.doc.get("s1").clip_to is None and p.doc.get("s1").group is None
    assert json.loads((d / "doc.v0.json").read_text())["version"] == 0
    assert json.loads((d / "doc.json").read_text())["version"] == 1
    assert p.history()[-1]["op"] == "migrate"
    R.render(p.doc, p.resolve)  # il riferimento rotto non rompe più il render
    apply_op(p, "move_layer", {"layer_id": "s1", "dx": 5})
    assert (d / "doc.json.bak").exists()

    new = dict(old, version=99)
    (d / "doc.json").write_text(json.dumps(new), encoding="utf-8")
    with pytest.raises(FormatError, match="v99"):
        Project.open(d)
    (d / "doc.json").write_text('{"version": 1, "canvas": {', encoding="utf-8")
    with pytest.raises(FormatError, match="danneggiato.*doc.json.bak"):
        Project.open(d)
    bad = {"version": 1, "canvas": {"width": 10, "height": 10}, "layers": [], "colore_sbagliato": 1}
    (d / "doc.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(FormatError, match="campo sconosciuto 'colore_sbagliato'"):
        Project.open(d)


def test_svg_keeps_blend_and_opacity_layers(proj):
    """Il backend SVG di Skia scartava i livelli con opacità o modo di fusione: ora finiscono in un <g>."""
    p, _ = proj
    apply_op(p, "add_shape", {"shape": "ellipse", "x": 10, "y": 10, "width": 80, "height": 80, "fill": "#00A0E3"})
    apply_op(p, "add_shape", {"shape": "ellipse", "x": 50, "y": 10, "width": 80, "height": 80, "fill": "#E5007D"})
    apply_op(p, "update_layer", {"layer_id": "ellipse2", "patch": {"blend": "multiply"}})
    apply_op(p, "add_text", {"text": "Ciao", "x": 20, "y": 120, "size": 40, "color": "#000000"})
    apply_op(p, "update_layer", {"layer_id": "text1", "patch": {"opacity": 0.5}})
    r = export(p, "export/t.svg")
    svg = Path(r["path"]).read_text()
    assert "mix-blend-mode:multiply" in svg and 'opacity="0.5"' in svg
    assert svg.count('data-layer="') == 3 and len(set(__import__("re").findall(r'id="([^"]+)"', svg))) == \
        len(__import__("re").findall(r'id="([^"]+)"', svg))  # id unici dopo l'unione dei frammenti
    import xml.dom.minidom
    xml.dom.minidom.parseString(svg)  # SVG ben formato
