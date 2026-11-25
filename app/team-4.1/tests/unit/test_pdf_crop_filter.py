"""Text-panel filtering must preserve illustrations and numbered labels."""

from PIL import Image, ImageDraw

from scripts.filter_pdf_crops import classify


def panel(with_drawing=False):
    image = Image.new("RGB", (400, 300), "white")
    draw = ImageDraw.Draw(image)
    lines = []
    for y in (20, 40, 60, 80, 100, 120):
        text = "Noi dung luu y da co trong OCR"
        draw.text((20, y), text, fill="black")
        box = list(draw.textbbox((20, y), text))
        lines.append({"text": text, "bbox_pdf_points": box})
    draw.rectangle((5, 5, 395, 295), outline="black", width=2)
    if with_drawing:
        draw.ellipse((80, 160, 320, 280), outline="black", width=4)
        draw.line((80, 220, 320, 220), fill="black", width=4)
    return image, lines


def test_warning_box_with_only_text_is_filtered():
    image, lines = panel()
    assert classify(image, [0, 0, 400, 300], lines)["decision"] == "text_panel"


def test_illustration_with_source_text_is_kept():
    image, lines = panel(with_drawing=True)
    assert classify(image, [0, 0, 400, 300], lines)["decision"] == "keep"


def test_short_labels_or_absent_ocr_do_not_remove_a_figure():
    image, _ = panel(with_drawing=True)
    lines = [{"text": "1", "bbox_pdf_points": [0, 0, 400, 300]}]
    assert classify(image, [0, 0, 400, 300], lines)["decision"] == "keep"
    assert classify(image, [0, 0, 400, 300], [])["decision"] == "keep"


def test_notice_heading_outside_the_crop_does_not_affect_the_figure():
    image, lines = panel(with_drawing=True)
    lines += [{"text": "CHÚ", "bbox_pdf_points": [500, 20, 550, 30]}]
    result = classify(image, [0, 0, 400, 300], lines)
    assert result["decision"] == "keep" and result["notice_heading"] is False


def test_notice_heading_is_detected_even_if_short():
    image, lines = panel()
    lines += [{"text": "CHÚ", "bbox_pdf_points": [20, 2, 50, 15]}]
    result = classify(image, [0, 0, 400, 300], lines)
    assert result["decision"] == "text_panel" and result["notice_heading"] is True


def test_inline_icons_outside_the_crop_do_not_erase_its_pixels():
    image, lines = panel(with_drawing=True)
    assert classify(image, [0, 0, 400, 300], lines) == classify(
        image, [0, 0, 400, 300], lines, inline_icons=[[-100, -100, -50, -50]]
    )


def test_bitmap_focus_removes_external_text_but_preserves_the_complete_diagram():
    import pymupdf

    from scripts.filter_pdf_crops import tight_region, visual_core

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=200, height=160)
        page.insert_text((0, 20), "Paragraph outside the illustration", fontsize=10)
        page.draw_rect(pymupdf.Rect(40, 50, 160, 130), fill=(0.8, 0.8, 0.8))
        lines = [
            {"text": "Paragraph outside the illustration", "bbox_pdf_points": [0, 8, 190, 24]},
            {"text": "A paragraph on a different column", "bbox_pdf_points": [-200, -80, -50, -60]},
        ]
        core = visual_core(page, page.rect, lines)
        assert 38 <= core.x0 <= 41 and 48 <= core.y0 <= 51
        assert core.x1 >= 160 and core.y1 >= 130
        crop = tight_region(page.rect, page.rect, lines, [core])
        assert crop.y0 > 24
        assert crop.contains(pymupdf.Rect(40, 50, 160, 130))


def test_complete_bitmap_is_recovered_when_old_region_clipped_its_lower_edge():
    import pymupdf

    from scripts.filter_pdf_crops import embedded_regions, tight_region

    original = pymupdf.Rect(10, 10, 200, 180)
    bitmap = pymupdf.Rect(80, 100, 200, 190)
    anchors = embedded_regions(original, [bitmap])
    assert anchors == [bitmap]
    assert tight_region(original, pymupdf.Rect(0, 0, 300, 300), [], anchors).contains(bitmap)


def test_dotted_contents_leaders_do_not_count_as_an_illustration():
    image, lines = panel()
    draw = ImageDraw.Draw(image)
    for y in (20, 40, 60, 80, 100, 120):
        for x in range(220, 385, 4):
            draw.rectangle((x, y + 4, x + 1, y + 5), fill="black")
    assert classify(image, [0, 0, 400, 300], lines)["decision"] == "text_panel"


def test_inline_button_can_be_ignored_without_discarding_its_ocr_text():
    image, lines = panel()
    ImageDraw.Draw(image).rectangle((20, 180, 49, 199), fill="black")
    assert (
        classify(image, [0, 0, 400, 300], lines, inline_icons=[[20, 180, 50, 200]])["decision"]
        == "text_panel"
    )


def test_icon_dictionary_is_protected_but_one_inline_button_is_not():
    import pymupdf

    from scripts.filter_pdf_crops import embedded_regions

    region = pymupdf.Rect(0, 0, 200, 200)
    button = pymupdf.Rect(10, 10, 29, 22)
    assert embedded_regions(region, [button]) == []
    icons = [pymupdf.Rect(10, y, 30, y + 20) for y in (10, 50, 90)]
    assert embedded_regions(region, icons) == icons


def test_visual_focus_preserves_separate_parts_of_a_composite_illustration():
    import pymupdf

    from scripts.filter_pdf_crops import visual_core

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=200, height=180)
        logo = pymupdf.Rect(20, 10, 90, 50)
        photo = pymupdf.Rect(20, 80, 180, 160)
        page.draw_rect(logo, fill=(0.2, 0.2, 0.2))
        page.draw_rect(photo, fill=(0.7, 0.7, 0.7))
        core = visual_core(page, page.rect, [], [logo])
        assert core.contains(logo) and core.contains(photo)


def test_separate_heading_bar_does_not_expand_a_bitmap_crop_back_to_the_whole_page():
    import pymupdf

    from scripts.filter_pdf_crops import visual_core

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=300, height=300)
        page.draw_rect(pymupdf.Rect(10, 10, 290, 20), fill=(0.8, 0, 0))
        diagram = pymupdf.Rect(160, 160, 280, 280)
        page.draw_rect(diagram, fill=(0.8, 0.8, 0.8))
        core = visual_core(page, page.rect, [], [diagram])
        assert core.contains(diagram)
        assert core.y0 > 150 and core.x0 > 150


def test_recrop_is_checked_again_after_neighbouring_illustration_is_removed():
    from scripts.filter_pdf_crops import check_final_crop

    image, lines = panel(with_drawing=True)
    assert classify(image, [0, 0, 400, 300], lines)["decision"] == "keep"
    paragraph = image.crop((0, 0, 400, 145))
    assert check_final_crop(paragraph, [0, 0, 400, 145], lines, [])["decision"] == "text_panel"


def test_large_bitmap_containing_only_text_is_not_automatically_protected():
    import pymupdf

    from scripts.filter_pdf_crops import check_final_crop

    image, lines = panel()
    assert (
        check_final_crop(image, [0, 0, 400, 300], lines, [pymupdf.Rect(0, 0, 400, 300)])["decision"]
        == "text_panel"
    )


def test_recognized_short_words_are_measured_as_text_without_becoming_prose_lines():
    image = Image.new("RGB", (250, 100), "white")
    draw = ImageDraw.Draw(image)
    lines = []
    for y, text in [(5, "Guong"), (25, "Cua"), (45, "dien")]:
        draw.text((10, y), text, fill="black")
        lines.append({"text": text, "bbox_pdf_points": list(draw.textbbox((10, y), text))})
    result = classify(image, [0, 0, 250, 100], lines)
    assert result["text_ink_coverage"] > 0.99
    assert result["text_lines"] == 0  # Do not reject an illustration just for short labels.


def test_repeated_boxed_pictograms_survive_even_with_much_source_text():
    image, lines = panel()
    draw = ImageDraw.Draw(image)
    for y in (170, 205, 240):
        draw.rectangle((30, y, 50, y + 20), outline="black", width=2)
    result = classify(image, [0, 0, 400, 300], lines)
    assert result["pictogram_grid"] and result["decision"] == "keep"


def test_varying_gray_illustration_is_not_confused_with_its_text_caption():
    image, lines = panel()
    draw = ImageDraw.Draw(image)
    for x in range(220, 380):
        gray = 175 + (x - 220) * 60 // 160
        draw.line((x, 170, x, 270), fill=(gray, gray, gray))
    result = classify(image, [0, 0, 400, 300], lines)
    assert result["shaded_visual"] and result["decision"] == "keep"


def test_uniform_gray_notice_heading_is_not_a_shaded_illustration():
    image, lines = panel()
    ImageDraw.Draw(image).rectangle((10, 150, 390, 175), fill=(200, 200, 200))
    assert classify(image, [0, 0, 400, 300], lines)["shaded_visual"] is False
