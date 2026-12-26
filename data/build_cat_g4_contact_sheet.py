"""Build a review-only CAT-G4 sheet; source rasters and review states stay unchanged."""
import hashlib
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version

from import_chatgpt_images import preserve_bytes
from validate_cat_g4_assets import validate_assets

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/manifests/CAT_G4_ASSET_MANIFEST_2026-11-15.json"
SHEET = ROOT / "data/exports/catalogue_18_cat_g4/CAT_G4_CONTACT_SHEET_2026-11-15.png"
EVIDENCE = ROOT / "qa/evidence/CAT_G4_CONTACT_SHEET_LAYOUT_2026-11-15.json"


def render_contact_sheet(assets):
    regular_path = Path("C:/Windows/Fonts/segoeui.ttf")
    bold_path = Path("C:/Windows/Fonts/segoeuib.ttf")
    regular = ImageFont.truetype(str(regular_path), 52)
    name_font = ImageFont.truetype(str(bold_path), 74)
    heading = ImageFont.truetype(str(bold_path), 84)
    subtitle = ImageFont.truetype(str(regular_path), 46)
    merchant_font = ImageFont.truetype(str(bold_path), 66)
    footer_font = ImageFont.truetype(str(regular_path), 42)
    sheet = Image.new("RGB", (6790, 3544), "#F1F3F5")
    draw = ImageDraw.Draw(sheet)
    draw.text((60, 34), "CAT-G4 | Final product image review", font=heading, fill="#172534")
    draw.text((60, 144), "10 final main images | Human visual and rights approval pending",
              font=subtitle, fill="#465768")
    ordered_ids = [f"CATIMG-{merchant}{number:02}" for merchant in ("J", "H") for number in range(1, 6)]
    by_subject = {asset["subject_id"]: asset for asset in assets}
    slots = []
    for index, sid in enumerate(ordered_ids):
        asset = by_subject[sid]
        row, col = divmod(index, 5)
        row_top = 220 + row * 1652
        if col == 0:
            draw.text((60, row_top + 4), asset["merchant_name"], font=merchant_font, fill="#172534")
        x = 60 + col * 1342
        top = row_top + 90
        draw.rectangle((x, top, x + 1301, top + 1491), fill="white", outline="#CED6DF", width=3)
        image_rect = (x + 24, top + 24, x + 1278, top + 1278)
        source = ROOT / asset["relative_path"]
        with Image.open(source) as original:
            original.load()
            if original.mode != "RGB" or original.size != (1254, 1254):
                raise ValueError("Native-pixel layout requires the verified RGB1254-square originals")
            sheet.paste(original, image_rect[:2])
            source_pixels = hashlib.sha256(original.tobytes()).hexdigest()
        labels = []
        for text, font, offset, role, colour in (
            (asset["product_name"], name_font, 1302, "product_name", "#172534"),
            (sid, regular, 1400, "subject_id", "#465768"),
        ):
            position = (x + 651, top + offset)
            box = draw.textbbox(position, text, font=font, anchor="mt")
            if not (x + 24 <= box[0] and box[2] <= x + 1278
                    and image_rect[3] + 24 <= box[1] and box[3] <= top + 1468):
                raise ValueError("Caption must fit below its image without overlap: " + sid)
            draw.text(position, text, font=font, fill=colour, anchor="mt")
            labels.append({"role": role, "text": text, "position": list(position),
                           "bbox": list(box), "anchor": "mt", "font_size": font.size,
                           "font_path": str(bold_path if role == "product_name" else regular_path),
                           "fill": colour})
        slots.append({
            "subject_id": sid, "product_name": asset["product_name"],
            "merchant_id": asset["merchant_id"], "merchant_name": asset["merchant_name"],
            "source_path": asset["relative_path"], "source_sha256": asset["sha256"],
            "source_decoded_rgba_sha256": asset["decoded_rgba_sha256"],
            "source_rgb_pixel_sha256": source_pixels, "source_size": [1254, 1254],
            "image_rect": list(image_rect), "card_rect": [x, top, x + 1302, top + 1492],
            "caption_rect": [x + 24, top + 1302, x + 1278, top + 1468],
            "labels": labels,
        })
    draw.text((60, 3480), "Exact source pixels at 1:1 | Labels outside image panes | Originals unchanged",
              font=footer_font, fill="#465768")
    fonts = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in (regular_path, bold_path)}
    return sheet, {"grid": {"columns": 5, "rows": 2}, "native_source_pixels": True,
                   "resizing": False, "cropping": False, "font_sha256": fonts,
                   "pillow_version": pillow_version, "slots": slots}


def main():
    if SHEET.exists() or EVIDENCE.exists():
        raise FileExistsError("Review outputs already exist; no image or evidence overwrite permitted")
    manifest = json.loads(MANIFEST.read_bytes())
    plan = json.loads((ROOT / manifest["prompt_plan"]).read_bytes())
    validate_assets(plan, manifest)
    sheet, layout = render_contact_sheet(manifest["assets"])
    stream = io.BytesIO()
    sheet.save(stream, format="PNG")
    raw = stream.getvalue()
    layout.update({
        "sheet_path": SHEET.relative_to(ROOT).as_posix(), "sheet_format": "PNG",
        "sheet_mode": "RGB", "sheet_size": list(sheet.size),
        "sheet_sha256": hashlib.sha256(raw).hexdigest(),
        "sheet_rgb_pixel_sha256": hashlib.sha256(sheet.tobytes()).hexdigest(),
        "source_manifest": MANIFEST.relative_to(ROOT).as_posix(),
        "source_manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "review_state": "CONTACT_SHEET_ONLY; human visual/rights approval NOT_REVIEWED",
        "guard_audit": {
            "scope": "One asset-review compositor; no application or existing code changes",
            "reuse": "Existing validate_assets and preserve_bytes; installed Pillow/stdlib",
            "search": "Repository image/QA/resource code search found no existing compositor",
            "patterns": "No duplicated validator/decoder, registry, fallback or swallowed exception",
            "safeguards": "Fixed new outputs refuse overwrite; sources are opened read-only and pasted at native pixels",
            "verification": "Independent QA checks actual pane pixels, caption regions and source preservation",
        },
    })
    preserve_bytes(SHEET, raw)
    preserve_bytes(EVIDENCE, (json.dumps(layout, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"sheet": str(SHEET), "size": list(sheet.size), "subjects": len(layout["slots"]),
                      "sha256": layout["sheet_sha256"]}, indent=2))


if __name__ == "__main__":
    main()

