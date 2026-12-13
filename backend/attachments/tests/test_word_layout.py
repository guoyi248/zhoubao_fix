"""Word 排版回归；安装 LibreOffice 后，同时运行真实排版检查。"""

import io
from pathlib import Path
from zipfile import ZipFile

import fitz
import pytest
from docx import Document
from docx.shared import Inches, RGBColor

from attachments.converter import valid_word_source
from attachments.office_renderer import convert_with_libreoffice, libreoffice_binary
from attachments.word_package import normalize_word_package


def test_named_word_file_requires_a_word_document():
    source = Path(__file__).resolve().parents[3] / "tests/office-samples/sample_report.docx"
    assert valid_word_source(source.read_bytes(), ".docx")
    assert not valid_word_source(b"plain text renamed to .docx", ".docx")
    assert not valid_word_source(b"plain text renamed to .doc", ".doc")


def test_mixed_separator_directories_removed_without_changing_file_contents():
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as package:
        package.writestr("word/", b"")
        package.writestr("word@media/", b"")
        package.writestr("word@_rels/", b"")
        package.writestr("word/document.xml", b"<document/>")
        package.writestr("word/media/image1.png", b"image data")
        package.writestr("word/_rels/document.xml.rels", b"<Relationships/>")
    # Inject the producer's exact path bytes even on Windows, where ZipFile
    # normalizes backslashes when writing an entry.
    raw = buffer.getvalue().replace(b"word@", b"word\\")
    preview = normalize_word_package(raw)
    with ZipFile(io.BytesIO(raw)) as source, ZipFile(io.BytesIO(preview)) as fixed:
        assert len(source.infolist()) == 6
        assert fixed.namelist() == ["word/document.xml", "word/media/image1.png",
                                    "word/_rels/document.xml.rels"]
        for name in fixed.namelist():
            assert fixed.read(name) == source.read(name)
    assert normalize_word_package(preview) is preview


def test_word_windows_paths_repair_only_resolvable_internal_references():
    from lxml import etree

    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as package:
        package.writestr("word@document.xml", b"<document/>")
        package.writestr("word/media//image 1.png", b"image data")
        package.writestr("[Content_Types].xml", rb'<Types><Override PartName="\word\document.xml"/></Types>')
        package.writestr("_rels/.rels", rb'<Relationships><Relationship Target="word\document.xml"/></Relationships>')
        package.writestr("word@_rels/document.xml.rels", rb'''<Relationships>
            <Relationship Target="media\image%201.png"/>
            <Relationship Target="media\image%201.png" TargetMode="External"/>
            <Relationship Target="media\missing.png"/>
            <Relationship Target="\\host\share"/>
        </Relationships>''')
    raw = buffer.getvalue().replace(b"word@", b"word\\")
    assert valid_word_source(raw, ".docx")
    preview = normalize_word_package(raw)
    with ZipFile(io.BytesIO(preview)) as fixed:
        assert fixed.read("word/media/image 1.png") == b"image data"
        assert etree.fromstring(fixed.read("[Content_Types].xml"))[0].get("PartName") == "/word/document.xml"
        assert etree.fromstring(fixed.read("_rels/.rels"))[0].get("Target") == "word/document.xml"
        rels = etree.fromstring(fixed.read("word/_rels/document.xml.rels"))
        assert [rel.get("Target") for rel in rels] == [
            "media/image%201.png", r"media\image%201.png", r"media\missing.png", r"\\host\share",
        ]
    assert normalize_word_package(preview) is preview


@pytest.mark.parametrize("bad_name", ["word@document.xml", "word/../document.xml", "/document.xml", "C:@doc.xml"])
def test_ambiguous_or_unsafe_word_paths_are_rejected(bad_name):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as package:
        package.writestr("word/document.xml", b"<document/>")
        package.writestr(bad_name, b"other")
    with pytest.raises(ValueError, match="内部路径"):
        name = bad_name.encode()
        normalize_word_package(buffer.getvalue().replace(name, name.replace(b"@", b"\\")))


def test_word_path_repair_respects_xml_budget_before_reading_relationships(monkeypatch):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as package:
        package.writestr("word@document.xml", b"<document/>")
        package.writestr("_rels/.rels", b"\\" * 100)
    monkeypatch.setattr("attachments.word_preview_versions.MAX_WORD_XML_BYTES", 105)
    with pytest.raises(ValueError, match="排版数据"):
        normalize_word_package(buffer.getvalue().replace(b"word@", b"word\\"))


def test_word_failure_preserves_original_without_text_only_preview(local_files, monkeypatch, settings):
    import hashlib
    from types import SimpleNamespace

    from attachments.converter import convert_and_store

    data = (Path(__file__).resolve().parents[3] / "tests/office-samples/sample_report.docx").read_bytes()
    source = SimpleNamespace(pk="example", original_filename="test.docx", original_object_key="originals/test/source",
                             detected_mime="text/plain", source_sha256=hashlib.sha256(data).hexdigest())
    local_files.upload_stream(settings.S3_BUCKET_ORIGINALS, source.original_object_key, io.BytesIO(data))
    monkeypatch.setattr("attachments.office_renderer.libreoffice_binary", lambda: None)
    assert convert_and_store(source) is None
    assert local_files.download_to_bytes(settings.S3_BUCKET_ORIGINALS, source.original_object_key) == data


@pytest.mark.parametrize("mixed_paths", [False, True])
def test_word_image_color_table_and_pagination_survive_real_export(mixed_paths):
    if not libreoffice_binary():
        pytest.skip("安装 LibreOffice 后运行真实文档排版检查")
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Group weekly report"
    paragraph = document.add_paragraph()
    paragraph.add_run("Survey results").font.color.rgb = RGBColor(255, 0, 0)
    with fitz.open() as sample:
        chart = sample.new_page(width=80, height=40)
        chart.draw_rect(fitz.Rect(10, 10, 50, 25), fill=(0, .7, .2))
        document.add_picture(io.BytesIO(chart.get_pixmap().tobytes("png")), width=Inches(1.8))
    row = document.add_table(rows=1, cols=2).rows[0]
    row.cells[0].text, row.cells[1].text = "Sample A", "Sample B"
    document.add_page_break()
    document.add_paragraph("Follow-up")
    source = io.BytesIO()
    document.save(source)
    raw = source.getvalue()
    if mixed_paths:
        modified = io.BytesIO()
        with ZipFile(source) as original, ZipFile(modified, "w") as package:
            package.writestr("word@theme/", b"")
            for name in original.namelist():
                part = original.read(name)
                if name == "word/_rels/document.xml.rels":
                    part = part.replace(b'media/image1.png', rb'media\image1.png')
                package.writestr(name.replace("word/", "word@", 1), part)
        raw = modified.getvalue().replace(b"word@", b"word\\")
    ready = normalize_word_package(raw)
    assert (ready is not raw) == mixed_paths
    output = convert_with_libreoffice(ready, ".docx")
    assert output
    with fitz.open(stream=output, filetype="pdf") as pdf:
        assert len(pdf) == 2
        first, second = pdf[0], pdf[1]
        assert first.get_image_info() and not second.get_image_info()
        left, right = first.search_for("Sample A")[0], first.search_for("Sample B")[0]
        assert left.x1 < right.x0 and abs(left.y0 - right.y0) < 1
        spans = [span for block in first.get_text("dict")["blocks"] for line in block.get("lines", [])
                 for span in line["spans"]]
        assert any(s["color"] == 0xff0000 and "Survey results" in s["text"] for s in spans)
        assert "Follow-up" in second.get_text() and "Group weekly report" in second.get_text()
