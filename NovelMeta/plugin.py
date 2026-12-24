"""NovelMeta 2.2 — Sigil edit plugin, Windows, EPUB 3."""
from PySide6 import QtWidgets as W
from lxml import etree as ET
from novel_opf import Book
from novel_ui import Editor


def run(bk):
    app = W.QApplication.instance() or W.QApplication([])
    try:
        book = Book(bk)
    except (ET.XMLSyntaxError, ValueError) as error:
        W.QMessageBox.warning(None,"NovelMeta",str(error))
        return 1
    prefs = bk.getPrefs()
    editor = Editor(book,prefs,"dark" in bk.colorMode().lower())
    while editor.exec() == W.QDialog.Accepted:
        try:
            book.apply(bk,editor.values())
        except (ET.XMLSyntaxError, ValueError) as error:
            W.QMessageBox.warning(None,"NovelMeta",str(error))
            continue
        updates = {key:w.saved() for key,w in editor.words.items()}
        if any(prefs.get(k,[]) != v for k,v in updates.items()):
            prefs.update(updates)
            try:
                bk.savePrefs(prefs)
            except OSError as error:
                W.QMessageBox.warning(None,"NovelMeta",
                    "작품 정보는 적용했지만 이전 목록을 저장할 수 없습니다.\n"+str(error))
        break
    return 0
