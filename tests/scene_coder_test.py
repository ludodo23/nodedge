from PySide6.QtWidgets import QMainWindow

from nodedge.editor_widget import EditorWidget


def test_empty_scene_codegen_has_no_computational_blocks(qtbot):
    window = QMainWindow()
    editor = EditorWidget(window)
    qtbot.addWidget(editor)
    ordered, text = editor.scene.coder.generateCode()
    assert ordered == []
    assert "return []" in text
