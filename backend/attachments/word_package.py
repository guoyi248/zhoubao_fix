"""Repair unambiguous OOXML path errors in a Word preview copy."""

import io
import posixpath
import shutil
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree

from .word_preview_versions import validate_word_archive


def part_name(name: str) -> str:
    # ZipInfo.filename silently replaces backslashes on Windows. Read the
    # original spelling so Windows and the Linux conversion service agree.
    path = name.replace("\\", "/")
    if path.startswith("/") or ":" in path or "\x00" in path or ".." in path.split("/"):
        raise ValueError("Word 文件包含无效的内部路径")
    return posixpath.normpath(path)


def _repair_references(name, xml, parts):
    """Only change references that resolve to a real part in this document."""
    if b"\\" not in xml:
        return None
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(xml, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("Word 文件的引用包含不支持的文档类型声明")
    if name == "[Content_Types].xml":
        base, tag, attribute = "", "{*}Override", "PartName"
    else:
        # word/_rels/document.xml.rels describes references from word/document.xml.
        base = posixpath.dirname(posixpath.dirname(name))
        tag, attribute = "{*}Relationship", "Target"
    changed = False
    for node in root.iterchildren(tag):
        target = node.get(attribute, "")
        if "\\" not in target or node.get("TargetMode", "Internal") != "Internal":
            continue
        location, separator, fragment = target.partition("#")
        fixed = location.replace("\\", "/")
        path = unquote(fixed)
        if ":" in path or path.startswith("//") or "\\" in path:
            continue
        resolved = posixpath.normpath(path[1:] if path.startswith("/") else posixpath.join(base, path))
        if resolved in parts:
            node.set(attribute, fixed + separator + fragment)
            changed = True
    if changed:
        return etree.tostring(root, encoding="UTF-8", xml_declaration=True)
    return None


def normalize_word_package(data: bytes) -> bytes:
    with ZipFile(io.BytesIO(data)) as source:
        validate_word_archive(source)
        parts = {}
        changed = False
        for item in source.infolist():
            name = part_name(item.orig_filename)
            if item.orig_filename.endswith(("/", "\\")):
                if item.file_size:
                    raise ValueError("Word 文件包含异常目录数据")
                # Empty directory records are optional. Tencent Office emits
                # word\media/ etc., which causes LibreOffice to reject the ZIP.
                if item.orig_filename != name + "/":
                    changed = True
                continue
            if name in parts or name == ".":
                raise ValueError("Word 文件包含冲突的内部路径")
            parts[name] = item
            if name != item.orig_filename:
                changed = True

        replacements = {}
        for name, item in parts.items():
            if name == "[Content_Types].xml" or name.endswith(".rels"):
                xml = _repair_references(name, source.read(item), parts)
                if xml is not None:
                    replacements[name] = xml
        if not changed and not replacements:
            return data

        output = io.BytesIO()
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as target:
            for name, item in parts.items():
                if name in replacements:
                    target.writestr(name, replacements[name])
                else:
                    with source.open(item) as original, target.open(name, "w") as dest:
                        shutil.copyfileobj(original, dest)
        return output.getvalue()
